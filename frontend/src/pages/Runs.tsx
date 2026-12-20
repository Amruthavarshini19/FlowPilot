import { useState } from "react";
import { RefreshCcw } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Badge, Button } from "@/components/ui";
import { FormError } from "@/components/forms";
import { RunStatusBadge, TRIGGER_LABEL, ago, duration } from "@/components/run";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useRunCounts, useRuns, useWorkflows, useWs, type RunFilters } from "@/lib/queries";

const TABS = [
  { id: "all", label: "All" },
  { id: "attention", label: "Needs attention" },
  { id: "failed", label: "Failed" },
  { id: "active", label: "In progress" },
] as const;

export function Runs() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { base, canEdit } = useWs();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as (typeof TABS)[number]["id"]) ?? "all";
  const workflowId = params.get("workflow") ?? "";
  const [showTests, setShowTests] = useState(true);
  const [limit, setLimit] = useState(50);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const filters: RunFilters = {
    workflow_id: workflowId || undefined,
    include_tests: showTests,
    attention: tab === "attention" ? true : undefined,
    status: tab === "failed" ? "failed" : tab === "active" ? "active" : undefined,
  };
  const runs = useRuns(filters, limit);
  const counts = useRunCounts();
  const workflows = useWorkflows();

  const replay = useMutation({
    mutationFn: () => api<{ started: string[] }>(`${base}/runs/replay`, { method: "POST", body: { run_ids: [...selected] } }),
    onSuccess: () => {
      setSelected(new Set());
      qc.invalidateQueries({ queryKey: ["runs"] });
      qc.invalidateQueries({ queryKey: ["run-counts"] });
    },
  });

  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
    setSelected(new Set());
  };
  const items = runs.data?.items ?? [];
  const toggle = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  };

  return (
    <>
      <div className="pageHeading">
        <div>
          <Badge tone="success">
            <span className="pulse" /> LIVE
          </Badge>
          <h1>Runs</h1>
          <p>Every workflow execution, with each step's input, output and errors.</p>
        </div>
        {canEdit && (
          <Button variant="secondary" disabled={!selected.size || replay.isPending} onClick={() => replay.mutate()}>
            <RefreshCcw /> {replay.isPending ? "Replaying…" : `Replay selected${selected.size ? ` (${selected.size})` : ""}`}
          </Button>
        )}
      </div>
      <div className="filterBar">
        <select className="filterSelect" value={workflowId} onChange={(e) => set("workflow", e.target.value)} aria-label="Workflow">
          <option value="">All workflows</option>
          {workflows.data?.map((w) => (
            <option key={w.id} value={w.id}>
              {w.name}
            </option>
          ))}
        </select>
        <label className="checkbox inlineCheck">
          <input type="checkbox" checked={showTests} onChange={(e) => setShowTests(e.target.checked)} /> Show test runs
        </label>
      </div>
      <FormError error={replay.error} />
      <article className="panel runTable">
        <div className="tabs" role="tablist">
          {TABS.map((t) => (
            <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? "active" : ""} onClick={() => set("tab", t.id === "all" ? "" : t.id)}>
              {t.label}
              {t.id === "attention" && !!counts.data?.needs_attention && <b>{counts.data.needs_attention}</b>}
            </button>
          ))}
        </div>
        {runs.isLoading ? (
          <p className="emptyNote">Loading runs…</p>
        ) : items.length === 0 ? (
          <div className="emptyState">
            <h3>{tab === "attention" ? "Nothing needs attention" : "No runs yet"}</h3>
            <p>{tab === "attention" ? "Failed or uncertain runs appear here until someone replays or dismisses them." : "Runs appear here the moment a workflow starts: from a webhook, a schedule or a test run."}</p>
            {tab !== "attention" && (
              <div className="emptyActions">
                <Button onClick={() => navigate("/workflows")}>Open a workflow and test it</Button>
                <Button variant="ghost" onClick={() => navigate("/templates")}>
                  Browse templates
                </Button>
              </div>
            )}
          </div>
        ) : (
          <table>
            <thead>
              <tr>
                {canEdit && <th aria-label="Select" />}
                <th>Run</th>
                <th>Workflow</th>
                <th>Status</th>
                <th>Trigger</th>
                <th>Duration</th>
                <th>Started</th>
              </tr>
            </thead>
            <tbody>
              {items.map((r) => (
                <tr key={r.id} onClick={() => navigate(`/runs/${r.short_id}`)}>
                  {canEdit && (
                    <td onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label={`Select ${r.short_id}`} checked={selected.has(r.short_id)} onChange={() => toggle(r.short_id)} />
                    </td>
                  )}
                  <td>
                    <code>{r.short_id}</code>
                    {r.is_test && <span className="testTag">TEST</span>}
                  </td>
                  <td>
                    <b>{r.workflow_name}</b>
                    {r.needs_attention && <small className="attentionNote">{r.attention_reason}</small>}
                  </td>
                  <td>
                    <RunStatusBadge status={r.status} />
                  </td>
                  <td>{TRIGGER_LABEL[r.trigger_type] ?? r.trigger_type}</td>
                  <td>{duration(r.duration_ms)}</td>
                  <td title={formatDateTime(r.created_at)}>{ago(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {runs.data?.next_before && (
          <div className="loadMore">
            <Button variant="ghost" onClick={() => setLimit(limit + 50)}>
              Show more
            </Button>
          </div>
        )}
      </article>
    </>
  );
}
