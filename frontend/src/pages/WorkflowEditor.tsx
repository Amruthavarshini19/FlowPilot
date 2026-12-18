import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Copy,
  Download,
  Eye,
  History,
  MoreHorizontal,
  Pause,
  Play,
  Plus,
  Radio,
  Rocket,
  Trash2,
  X,
} from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { Badge, Button } from "@/components/ui";
import { FormError } from "@/components/forms";
import { Field, visible } from "@/components/fields";
import { HANDLE_LABEL, NodeIcon, WorkflowStatusBadge, ago, until } from "@/components/run";
import { api, type Definition, type FlowNode, type NodeTypeInfo, type RunSummary, type WorkflowDetail } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useNodeTypes, useWorkflow, useWs } from "@/lib/queries";

// ---- Graph editing helpers -------------------------------------------------------------

function uniqueId(def: Definition, label: string): string {
  const base = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 30) || "step";
  const start = /^[a-z]/.test(base) ? base : `s_${base}`;
  let id = start;
  let n = 2;
  while (def.nodes.some((x) => x.id === id)) id = `${start}_${n++}`;
  return id;
}

export function insertAfter(def: Definition, sourceId: string, handle: string, type: NodeTypeInfo): { def: Definition; id: string } {
  const id = uniqueId(def, type.label);
  const node: FlowNode = { id, type: type.type, name: type.label, config: structuredClone(type.defaults) };
  const moved = def.edges.filter((e) => e.source === sourceId && e.handle === handle);
  const kept = def.edges.filter((e) => !(e.source === sourceId && e.handle === handle));
  const firstHandle = type.handles[0];
  return {
    id,
    def: {
      nodes: [...def.nodes, node],
      edges: [...kept, { source: sourceId, target: id, handle }, ...moved.map((e) => ({ source: id, target: e.target, handle: firstHandle }))],
    },
  };
}

export function removeNode(def: Definition, id: string, type?: NodeTypeInfo): Definition {
  const incoming = def.edges.filter((e) => e.target === id);
  const outgoing = def.edges.filter((e) => e.source === id);
  const rest = def.edges.filter((e) => e.source !== id && e.target !== id);
  // A simple step is removed by joining what came before it to what came after it.
  const rejoin = type?.handles.length === 1 ? incoming.flatMap((i) => outgoing.map((o) => ({ source: i.source, target: o.target, handle: i.handle }))) : [];
  return { nodes: def.nodes.filter((n) => n.id !== id), edges: [...rest, ...rejoin] };
}

type Row = { node: FlowNode; via?: string; depth: number; parent?: string };

export function layout(def: Definition): { rows: Row[]; orphans: FlowNode[] } {
  const byId = Object.fromEntries(def.nodes.map((n) => [n.id, n]));
  const trigger = def.nodes.find((n) => n.type.startsWith("trigger."));
  const rows: Row[] = [];
  const seen = new Set<string>();
  const walk = (id: string, depth: number, via?: string, parent?: string) => {
    if (!byId[id]) return;
    if (seen.has(id)) {
      rows.push({ node: { ...byId[id], name: `↳ continues at “${byId[id].name}”` }, via, depth, parent: "__ref" });
      return;
    }
    seen.add(id);
    rows.push({ node: byId[id], via, depth, parent });
    def.edges.filter((e) => e.source === id).forEach((e) => walk(e.target, depth + (e.handle === "next" ? 0 : 1), e.handle === "next" ? undefined : e.handle, id));
  };
  if (trigger) walk(trigger.id, 0);
  return { rows, orphans: def.nodes.filter((n) => !seen.has(n.id)) };
}

// ---- Small pieces -------------------------------------------------------------------------

function Copyable({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="copyRow">
      <code title={text}>{text}</code>
      <button
        type="button"
        className="iconButton"
        aria-label={`Copy ${label}`}
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(text);
            setDone(true);
            setTimeout(() => setDone(false), 1500);
          } catch {
            /* clipboard blocked: the text is still selectable */
          }
        }}
      >
        {done ? <Check /> : <Copy />}
      </button>
    </div>
  );
}

function BlockPicker({ types, onPick, onClose }: { types: NodeTypeInfo[]; onPick: (t: NodeTypeInfo) => void; onClose: () => void }) {
  const groups: Array<[string, NodeTypeInfo[]]> = [
    ["Actions", types.filter((t) => t.category === "action")],
    ["Logic and timing", types.filter((t) => t.category === "logic")],
    ["Data", types.filter((t) => t.category === "data")],
  ];
  return (
    <div className="modalWrap" role="dialog" aria-modal="true" aria-label="Add a step">
      <div className="modal wide left">
        <button className="modalClose" onClick={onClose} aria-label="Close">
          <X />
        </button>
        <h2>Add a step</h2>
        {groups.map(([title, list]) => (
          <section key={title} className="pickerGroup">
            <label>{title.toUpperCase()}</label>
            <div className="pickerGrid">
              {list.map((t) => (
                <button key={t.type} className={`pickerItem cat-${t.category}`} onClick={() => onPick(t)}>
                  <span className="nodeIcon">
                    <NodeIcon icon={t.icon} />
                  </span>
                  <span>
                    <b>{t.label}</b>
                    <small>{t.description}</small>
                  </span>
                </button>
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

function RunDialog({ title, initial, onRun, onClose, pending, error, note }: {
  title: string; initial: string; onRun: (body: unknown) => void; onClose: () => void; pending: boolean; error: unknown; note: string;
}) {
  const [text, setText] = useState(initial);
  const [parseError, setParseError] = useState("");
  return (
    <div className="modalWrap" role="dialog" aria-modal="true" aria-label={title}>
      <div className="modal wide left">
        <button className="modalClose" onClick={onClose} aria-label="Close">
          <X />
        </button>
        <h2>{title}</h2>
        <p>{note}</p>
        <label htmlFor="run-body">Data to start with (JSON)</label>
        <textarea id="run-body" className="mono bigArea" rows={12} value={text} onChange={(e) => setText(e.target.value)} />
        {parseError && <p className="formError">{parseError}</p>}
        <FormError error={error} />
        <div className="formActions">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button
            disabled={pending}
            onClick={() => {
              try {
                const body = text.trim() ? JSON.parse(text) : {};
                if (typeof body !== "object" || Array.isArray(body)) throw new Error("Use a JSON object, like {\"name\": \"Priya\"}.");
                setParseError("");
                onRun(body);
              } catch (e) {
                setParseError(e instanceof Error ? `Not valid JSON: ${e.message}` : "Not valid JSON.");
              }
            }}
          >
            <Play /> {pending ? "Starting…" : "Start run"}
          </Button>
        </div>
      </div>
    </div>
  ); // prettier-ignore
}

// ---- The page ------------------------------------------------------------------------------

export function WorkflowEditor() {
  const { workflowId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { base, canEdit } = useWs();
  const wf = useWorkflow(workflowId);
  const nodeTypes = useNodeTypes();
  const types = useMemo(() => Object.fromEntries((nodeTypes.data ?? []).map((t) => [t.type, t])), [nodeTypes.data]);

  const [def, setDef] = useState<Definition | null>(null);
  const [name, setName] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [adding, setAdding] = useState<{ source: string; handle: string } | null>(null);
  const [dialog, setDialog] = useState<"test" | "run" | "publish" | null>(null);
  const [menu, setMenu] = useState(false);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "dirty" | "error">("saved");
  const [secret, setSecret] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const loadedFor = useRef<string | null>(null);

  useEffect(() => {
    if (wf.data && loadedFor.current !== wf.data.id) {
      loadedFor.current = wf.data.id;
      setDef(wf.data.draft_definition);
      setName(wf.data.name);
      setSelected(wf.data.draft_definition.nodes.find((n) => n.type.startsWith("trigger."))?.id ?? null);
    }
  }, [wf.data]);

  const key = ["workflow", base, workflowId];
  const setDetail = (d: WorkflowDetail) => {
    qc.setQueryData(key, d);
    qc.invalidateQueries({ queryKey: ["workflows"] });
  };

  const save = useMutation({
    mutationFn: (body: { definition?: Definition; name?: string }) => api<WorkflowDetail>(`${base}/workflows/${workflowId}`, { method: "PATCH", body }),
    onMutate: () => setSaveState("saving"),
    onSuccess: (d) => {
      setDetail(d);
      setSaveState("saved");
    },
    onError: () => setSaveState("error"),
  });

  const queueSave = (body: { definition?: Definition; name?: string }) => {
    setSaveState("dirty");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => save.mutate(body), 700);
  };
  const update = (next: Definition) => {
    setDef(next);
    queueSave({ definition: next });
  };
  useEffect(() => () => clearTimeout(timer.current), []);

  const action = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => api<WorkflowDetail>(`${base}/workflows/${workflowId}/${path}`, { method: "POST", body: body ?? {} }),
    onSuccess: (d) => {
      setDetail(d);
      setDef(d.draft_definition);
      setDialog(null);
    },
  });
  const start = useMutation({
    mutationFn: ({ kind, body }: { kind: "test" | "run"; body: unknown }) => api<RunSummary>(`${base}/workflows/${workflowId}/${kind}`, { method: "POST", body: { body } }),
    onSuccess: (r) => navigate(`/runs/${r.short_id}`),
  });
  const remove = useMutation({
    mutationFn: () => api<void>(`${base}/workflows/${workflowId}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workflows"] });
      navigate("/workflows");
    },
  });

  if (wf.isLoading || !def || !nodeTypes.data) return <p className="emptyNote">Loading workflow…</p>;
  if (wf.isError || !wf.data) return <div className="emptyState"><h3>Workflow not found</h3><Button onClick={() => navigate("/workflows")}>Back to workflows</Button></div>; // prettier-ignore

  const w = wf.data;
  const { rows, orphans } = layout(def);
  const node = def.nodes.find((n) => n.id === selected) ?? null;
  const nt = node ? types[node.type] : undefined;
  const isTrigger = !!node?.type.startsWith("trigger.");
  const triggerNode = def.nodes.find((n) => n.type.startsWith("trigger."));
  const issuesFor = (id: string) => w.issues.filter((i) => i.node_id === id);
  const sampleBody = JSON.stringify(
    (w.sample_input?.body as object | undefined) ??
      (() => {
        try {
          return JSON.parse(String(triggerNode?.config.sample_input ?? "{}"));
        } catch {
          return {};
        }
      })(),
    null,
    2,
  );
  const blocking = saveState === "saving" || saveState === "dirty";

  const setNode = (patch: Partial<FlowNode>) => update({ ...def, nodes: def.nodes.map((n) => (n.id === node!.id ? { ...n, ...patch } : n)) });
  const setConfig = (k: string, v: unknown) => setNode({ config: { ...node!.config, [k]: v } });
  const changeTrigger = (type: string) => {
    const t = types[type];
    update({ ...def, nodes: def.nodes.map((n) => (n.id === triggerNode!.id ? { ...n, type, name: t.label, config: structuredClone(t.defaults) } : n)) });
  };

  return (
    <div className="editor">
      <div className="editorTop">
        <div className="editorTitle">
          <Button variant="ghost" onClick={() => navigate("/workflows")} aria-label="Back to workflows">
            <ArrowRight className="back" />
          </Button>
          <div>
            <input className="titleInput" value={name} aria-label="Workflow name" disabled={!canEdit}
              onChange={(e) => { setName(e.target.value); if (e.target.value.trim()) queueSave({ name: e.target.value.trim() }); }} /> {/* prettier-ignore */}
            <span className="editorMeta">
              <WorkflowStatusBadge status={w.status} />
              {w.active_version ? <span>Live version v{w.active_version}</span> : <span>Never published</span>}
              {w.has_unpublished_changes && w.active_version && <Badge tone="warning">Unpublished changes</Badge>}
              <span className={`saveState ${saveState}`}>
                {saveState === "saving" ? "Saving…" : saveState === "dirty" ? "Unsaved" : saveState === "error" ? "Couldn't save. Check your connection." : "Draft saved"}
              </span>
            </span>
          </div>
        </div>
        {canEdit && (
          <div className="editorActions">
            <Button variant="secondary" onClick={() => setDialog("test")} disabled={blocking}>
              <Play /> Test run
            </Button>
            {w.status === "active" && w.trigger_type === "manual" && (
              <Button variant="secondary" onClick={() => setDialog("run")}>
                <Rocket /> Run now
              </Button>
            )}
            {w.status === "active" && (
              <Button variant="secondary" onClick={() => action.mutate({ path: "pause" })}>
                <Pause /> Pause
              </Button>
            )}
            {w.status === "paused" && (
              <Button variant="secondary" onClick={() => action.mutate({ path: "resume" })}>
                <Play /> Resume
              </Button>
            )}
            <Button onClick={() => setDialog("publish")} disabled={blocking || w.issues.length > 0 || (!w.has_unpublished_changes && w.status !== "draft")}
              title={w.issues.length ? "Fix the problems listed first" : undefined}>
              <Rocket /> {w.active_version ? "Publish changes" : "Publish"}
            </Button> {/* prettier-ignore */}
            <div className="menuAnchor">
              <Button variant="ghost" onClick={() => setMenu(!menu)} aria-label="More actions">
                <MoreHorizontal />
              </Button>
              {menu && (
                <div className="menu right" role="menu" onMouseLeave={() => setMenu(false)}>
                  <button role="menuitem" onClick={async () => {
                    const d = await api<WorkflowDetail>(`${base}/workflows/${workflowId}/duplicate`, { method: "POST" });
                    qc.invalidateQueries({ queryKey: ["workflows"] });
                    setMenu(false);
                    navigate(`/workflows/${d.id}`);
                  }}><Copy /> Duplicate</button> {/* prettier-ignore */}
                  <button role="menuitem" onClick={async () => {
                    const data = await api<object>(`${base}/workflows/${workflowId}/export`);
                    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
                    const a = Object.assign(document.createElement("a"), { href: url, download: `${w.name.replace(/[^\w\- ]+/g, "")}.flowpilot.json` });
                    a.click();
                    URL.revokeObjectURL(url);
                    setMenu(false);
                  }}><Download /> Export as JSON</button> {/* prettier-ignore */}
                  <button role="menuitem" onClick={() => navigate(`/runs?workflow=${w.id}`)}><History /> Runs of this workflow</button>
                  <hr />
                  <button role="menuitem" className="danger" onClick={() => {
                    if (window.confirm(`Delete “${w.name}” and all its run history? This can't be undone.`)) remove.mutate();
                  }}><Trash2 /> Delete workflow</button> {/* prettier-ignore */}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
      <FormError error={action.error ?? remove.error ?? save.error} />

      <div className="editorBody">
        <section className="flowColumn">
          {w.issues.length > 0 && (
            <div className="issueBox">
              <b>
                <AlertTriangle /> {w.issues.length} thing{w.issues.length === 1 ? "" : "s"} to fix before publishing
              </b>
              <ul>
                {w.issues.map((i, n) => (
                  <li key={n}>
                    {i.node_id ? (
                      <button className="linkButton" onClick={() => setSelected(i.node_id)}>
                        {i.message}
                      </button>
                    ) : (
                      i.message
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="flowList">
            {rows.map((row, idx) => {
              const t = types[row.node.type];
              const isRef = row.parent === "__ref";
              const handles = isRef ? [] : (t?.handles ?? []);
              const hasNext = (h: string) => def.edges.some((e) => e.source === row.node.id && e.handle === h);
              return (
                <div key={`${row.node.id}-${idx}`} className="flowRow" style={{ marginLeft: row.depth * 32 }}>
                  {row.via && <span className="branchLabel">{HANDLE_LABEL[row.via] ?? row.via}</span>}
                  <button className={`stepNode cat-${t?.category ?? "action"} ${selected === row.node.id && !isRef ? "selected" : ""} ${issuesFor(row.node.id).length ? "hasIssue" : ""} ${isRef ? "ref" : ""}`}
                    onClick={() => !isRef && setSelected(row.node.id)}> {/* prettier-ignore */}
                    <span className="nodeIcon">
                      <NodeIcon icon={t?.icon ?? ""} />
                    </span>
                    <span>
                      <b>{row.node.name}</b>
                      <small>{t?.label ?? row.node.type}</small>
                    </span>
                    {issuesFor(row.node.id).length > 0 && <AlertTriangle className="issueIcon" />}
                  </button>
                  {canEdit &&
                    handles.map((h) => (
                      <button key={h} className="addStep" onClick={() => setAdding({ source: row.node.id, handle: h })}>
                        <Plus /> {handles.length > 1 ? `Add to “${HANDLE_LABEL[h] ?? h}”` : hasNext(h) ? "Insert step" : "Add step"}
                      </button>
                    ))}
                </div>
              );
            })}
            {orphans.length > 0 && (
              <div className="orphans">
                <b>Not connected</b>
                {orphans.map((n) => (
                  <button key={n.id} className={`stepNode ${selected === n.id ? "selected" : ""}`} onClick={() => setSelected(n.id)}>
                    <span className="nodeIcon">
                      <NodeIcon icon={types[n.type]?.icon ?? ""} />
                    </span>
                    <span>
                      <b>{n.name}</b>
                      <small>Delete it, or add it again from an earlier step</small>
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <details className="versions">
            <summary>
              <History /> Version history ({w.versions.length})
            </summary>
            {w.versions.length === 0 && <p className="emptyNote">Publishing creates version 1.</p>}
            {w.versions.map((v) => (
              <div key={v.number} className="versionRow">
                <b>v{v.number}</b>
                <span>
                  {formatDateTime(v.created_at)}
                  {v.note ? ` · ${v.note}` : ""}
                </span>
                {v.active ? <Badge tone="success">Live</Badge> : canEdit && (
                  <Button variant="ghost" onClick={() => window.confirm(`Make version ${v.number} live again? Your current draft will be replaced.`) && action.mutate({ path: `versions/${v.number}/restore` })}>
                    Restore
                  </Button>
                )} {/* prettier-ignore */}
              </div>
            ))}
          </details>
        </section>

        <aside className="configPanel">
          {!node || !nt ? (
            <p className="emptyNote">Select a step to change its settings.</p>
          ) : (
            <>
              <div className="panelHead">
                <div>
                  <h3>{node.name}</h3>
                  <p>{nt.description}</p>
                </div>
                {canEdit && !isTrigger && (
                  <Button variant="ghost" aria-label="Delete step" onClick={() => { update(removeNode(def, node.id, nt)); setSelected(triggerNode?.id ?? null); }}>
                    <Trash2 />
                  </Button>
                )} {/* prettier-ignore */}
              </div>
              {issuesFor(node.id).map((i, n) => (
                <p key={n} className="formError">
                  <AlertTriangle /> {i.message}
                </p>
              ))}
              <fieldset disabled={!canEdit} className="plainFieldset">
                <div className="field">
                  <label htmlFor="step-name">Step name</label>
                  <input id="step-name" value={node.name} onChange={(e) => setNode({ name: e.target.value })} />
                </div>
                {isTrigger && (
                  <div className="field">
                    <label htmlFor="trigger-type">Starts when</label>
                    <select id="trigger-type" value={node.type} onChange={(e) => changeTrigger(e.target.value)}>
                      {Object.values(types).filter((t) => t.category === "trigger").map((t) => (
                        <option key={t.type} value={t.type}>{t.label}: {t.description}</option>
                      ))} {/* prettier-ignore */}
                    </select>
                  </div>
                )}
                {node.type === "trigger.webhook" && (
                  <div className="triggerBox">
                    <label>Webhook URL</label>
                    <Copyable text={w.webhook_url} label="webhook URL" />
                    <small className="fieldHelp">
                      Send a POST with JSON or form data. {w.status === "active" && w.trigger_type === "webhook" ? "Live: every request starts a run." : "Not live yet. Publish, or listen for one test event."}
                    </small>
                    {canEdit && (
                      <div className="buttonRow">
                        <Button variant="secondary" onClick={() => action.mutate({ path: "listen" })} disabled={w.listening}>
                          <Radio /> {w.listening ? `Listening… (${until(w.listen_until!)} left)` : "Listen for a test event"}
                        </Button>
                        <Button variant="ghost" onClick={async () => setSecret((await api<{ secret: string }>(`${base}/workflows/${workflowId}/webhook-secret`)).secret)}>
                          <Eye /> Signing secret
                        </Button> {/* prettier-ignore */}
                      </div>
                    )}
                    {secret && <Copyable text={secret} label="signing secret" />}
                    {w.sample_input?.body !== undefined && (
                      <>
                        <label>Latest sample data (use as {"{{ trigger.body.… }}"})</label>
                        <pre className="jsonBlock small">{JSON.stringify(w.sample_input.body, null, 2)}</pre>
                      </>
                    )}
                  </div>
                )}
                {node.type === "trigger.schedule" && w.status === "active" && w.next_run_at && (
                  <p className="hint">Next run: {formatDateTime(w.next_run_at)} ({until(w.next_run_at)} from now)</p>
                )}
                {nt.fields.filter((f) => visible(f, node.config)).map((f) => (
                  <Field key={f.key} field={f} value={node.config[f.key]} onChange={(v) => setConfig(f.key, v)} />
                ))} {/* prettier-ignore */}
                {nt.fields.some((f) => f.template) && (
                  <div className="hint">
                    Use data from earlier: <code>{"{{ trigger.body.name }}"}</code>, <code>{"{{ steps.step_id.field }}"}</code>, inside loops{" "}
                    <code>{"{{ item.email }}"}</code>. Formats: <code>| inr</code> <code>| inr_paise</code> <code>| datetime_ist</code> <code>| phone_in</code>.
                    Step ids here:{" "}
                    {def.nodes.filter((n) => n.id !== node.id).map((n) => <code key={n.id}>{n.id}</code>)} {/* prettier-ignore */}
                  </div>
                )}
              </fieldset>
            </>
          )}
          <p className="pageNote">Last run {ago(w.last_run_at)}.</p>
        </aside>
      </div>

      {adding && (
        <BlockPicker
          types={Object.values(types).filter((t) => t.category !== "trigger")}
          onClose={() => setAdding(null)}
          onPick={(t) => {
            const res = insertAfter(def, adding.source, adding.handle, t);
            update(res.def);
            setSelected(res.id);
            setAdding(null);
          }}
        />
      )}
      {dialog === "test" && (
        <RunDialog title="Test run" initial={sampleBody} pending={start.isPending} error={start.error} onClose={() => setDialog(null)}
          note="Runs your current draft. Emails go only to you, marked [TEST]. Sheets and HTTP POSTs are previewed unless the step says to send during tests."
          onRun={(body) => start.mutate({ kind: "test", body })} />
      )} {/* prettier-ignore */}
      {dialog === "run" && (
        <RunDialog title="Run now" initial={sampleBody} pending={start.isPending} error={start.error} onClose={() => setDialog(null)}
          note="Runs the live version for real: emails go to their real recipients." onRun={(body) => start.mutate({ kind: "run", body })} />
      )} {/* prettier-ignore */}
      {dialog === "publish" && (
        <div className="modalWrap" role="dialog" aria-modal="true" aria-label="Publish">
          <div className="modal">
            <h2>{w.active_version ? `Publish version ${w.active_version + 1}?` : "Publish this workflow?"}</h2>
            <p>
              {w.trigger_type === "webhook" || triggerNode?.type === "trigger.webhook"
                ? "It goes live immediately: every request to the webhook URL starts a real run."
                : triggerNode?.type === "trigger.schedule"
                  ? "It goes live immediately and runs on its schedule."
                  : "It goes live immediately. Start runs with Run now."}{" "}
              The previous version stays in the history.
            </p>
            <FormError error={action.error} />
            <div>
              <Button variant="secondary" onClick={() => setDialog(null)}>Cancel</Button>
              <Button onClick={() => action.mutate({ path: "publish" })} disabled={action.isPending}>
                <Rocket /> {action.isPending ? "Publishing…" : "Publish"}
              </Button>
            </div>
          </div>
        </div>
      )} {/* prettier-ignore */}
    </div>
  );
}
