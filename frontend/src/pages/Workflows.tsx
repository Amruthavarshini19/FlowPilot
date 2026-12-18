import { useRef, useState } from "react";
import { FileUp, LayoutTemplate, Plus, Workflow as WorkflowIcon, X } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Badge, Button, IconTile } from "@/components/ui";
import { FormError } from "@/components/forms";
import { TRIGGER_LABEL, WorkflowStatusBadge, ago } from "@/components/run";
import { ApiError, api, type WorkflowDetail } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useWorkflows, useWs } from "@/lib/queries";

export function useCreateWorkflow() {
  const { base } = useWs();
  const navigate = useNavigate();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { template_key?: string; name?: string; definition?: unknown; description?: string; import?: boolean }) =>
      api<WorkflowDetail>(`${base}/workflows${body.import ? "/import" : ""}`, { method: "POST", body }),
    onSuccess: (wf) => {
      qc.invalidateQueries({ queryKey: ["workflows"] });
      navigate(`/workflows/${wf.id}`);
    },
  });
}

function NewWorkflowDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const create = useCreateWorkflow();
  const file = useRef<HTMLInputElement>(null);
  const [importError, setImportError] = useState("");

  const importFile = async (f: File) => {
    setImportError("");
    try {
      const data = JSON.parse(await f.text());
      if (!data.definition?.nodes) throw new Error("This file isn't a FlowPilot workflow export.");
      create.mutate({ import: true, name: data.name, description: data.description, definition: data.definition });
    } catch (e) {
      setImportError(e instanceof Error ? e.message : "Couldn't read that file.");
    }
  };

  return (
    <div className="modalWrap" role="dialog" aria-modal="true" aria-label="New workflow">
      <div className="modal wide">
        <button className="modalClose" onClick={onClose} aria-label="Close">
          <X />
        </button>
        <h2>New workflow</h2>
        <p>Start from a ready-made template, a blank canvas, or a workflow you exported earlier.</p>
        <div className="choiceGrid three">
          <button onClick={() => navigate("/templates")}>
            <IconTile>
              <LayoutTemplate />
            </IconTile>
            <span className="choiceText">
              <b>From a template</b>
              <small>Enquiries, payments, reminders, Sheets and more</small>
            </span>
          </button>
          <button onClick={() => create.mutate({ name: "Untitled workflow" })} disabled={create.isPending}>
            <IconTile>
              <Plus />
            </IconTile>
            <span className="choiceText">
              <b>Start blank</b>
              <small>A manual trigger; add steps yourself</small>
            </span>
          </button>
          <button onClick={() => file.current?.click()} disabled={create.isPending}>
            <IconTile>
              <FileUp />
            </IconTile>
            <span className="choiceText">
              <b>Import JSON</b>
              <small>A file from Export on another workflow</small>
            </span>
          </button>
        </div>
        <input ref={file} type="file" accept="application/json,.json" hidden onChange={(e) => e.target.files?.[0] && importFile(e.target.files[0])} />
        {importError && <p className="formError">{importError}</p>}
        <FormError error={create.error} />
      </div>
    </div>
  );
}

export function Workflows() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const { canEdit } = useWs();
  const workflows = useWorkflows();
  const showNew = params.get("new") === "1";

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Workflows</h1>
          <p>Build, publish and monitor every automation in this workspace.</p>
        </div>
        {canEdit && (
          <Button onClick={() => setParams({ new: "1" })}>
            <Plus /> Create workflow
          </Button>
        )}
      </div>
      {workflows.isLoading && <p className="emptyNote">Loading workflows…</p>}
      {workflows.isError && <p className="formError">{workflows.error instanceof ApiError ? workflows.error.message : "Couldn't load workflows."}</p>}
      {workflows.data?.length === 0 && (
        <div className="emptyState">
          <IconTile>
            <WorkflowIcon />
          </IconTile>
          <h3>No workflows yet</h3>
          <p>Pick a template to have your first automation running in a few minutes.</p>
          <Button onClick={() => navigate("/templates")}>
            <LayoutTemplate /> Browse templates
          </Button>
        </div>
      )}
      <div className="workflowGrid">
        {workflows.data?.map((w) => (
          <article className="panel workflowCard" key={w.id} onClick={() => navigate(`/workflows/${w.id}`)}>
            <div>
              <IconTile>
                <WorkflowIcon />
              </IconTile>
              <WorkflowStatusBadge status={w.status} />
            </div>
            <h3>{w.name}</h3>
            <p>
              {TRIGGER_LABEL[w.trigger_type ?? ""] ?? "No trigger"}
              {w.active_version ? ` · v${w.active_version}` : ""}
              {w.next_run_at && w.status === "active" ? ` · next run ${formatDateTime(w.next_run_at)}` : ""}
            </p>
            <p>Last run {ago(w.last_run_at)}</p>
            <div>
              <span>{w.success_rate_7d != null ? `${w.success_rate_7d}% success` : "No finished runs"}</span>
              <b>
                {w.runs_7d ?? 0} runs · 7 days
                {!!w.attention && (
                  <Badge tone="error">
                    {w.attention} need{w.attention === 1 ? "s" : ""} attention
                  </Badge>
                )}
              </b>
            </div>
          </article>
        ))}
      </div>
      {showNew && <NewWorkflowDialog onClose={() => setParams({})} />}
    </>
  );
}
