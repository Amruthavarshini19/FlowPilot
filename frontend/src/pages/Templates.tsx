import { useMemo } from "react";
import { ArrowRight, LayoutTemplate, Sparkles, X } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Badge, Button } from "@/components/ui";
import { FormError } from "@/components/forms";
import { NodeIcon } from "@/components/run";
import { handleLabel } from "@/lib/handles";
import { api, type NodeTypeInfo, type Template, type Workspace } from "@/lib/api";
import { useNodeTypes, useTemplates, useWs } from "@/lib/queries";
import { useCreateWorkflow } from "./Workflows";

/** Steps in run order, with the path label that leads to each (Yes / No / Each item…). */
export function orderedSteps(t: { definition: Template["definition"] }) {
  const { nodes, edges } = t.definition;
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const trigger = nodes.find((n) => n.type.startsWith("trigger."));
  const out: Array<{ node: (typeof nodes)[number]; via?: string; depth: number }> = [];
  const seen = new Set<string>();
  const walk = (id: string, depth: number, via?: string) => {
    if (seen.has(id) || !byId[id]) return;
    seen.add(id);
    out.push({ node: byId[id], via, depth });
    edges.filter((e) => e.source === id).forEach((e) => walk(e.target, depth + (e.handle === "next" ? 0 : 1), e.handle === "next" ? undefined : e.handle));
  };
  if (trigger) walk(trigger.id, 0);
  return out;
}

function TemplatePreview({ t, types, onClose }: { t: Template; types: Record<string, NodeTypeInfo>; onClose: () => void }) {
  const create = useCreateWorkflow();
  const { canEdit } = useWs();
  return (
    <div className="modalWrap" role="dialog" aria-modal="true" aria-label={t.name}>
      <div className="modal wide left">
        <button className="modalClose" onClick={onClose} aria-label="Close">
          <X />
        </button>
        <Badge>{t.category}</Badge>
        <h2>{t.name}</h2>
        <p>{t.description}</p>
        <div className="flowList compact">
          {orderedSteps(t).map(({ node, via, depth }) => (
            <div key={node.id} className="flowRow" style={{ marginLeft: depth * 28 }}>
              {via && <span className="branchLabel">{handleLabel(via)}</span>}
              <div className={`stepNode cat-${types[node.type]?.category ?? "action"}`}>
                <span className="nodeIcon">
                  <NodeIcon icon={types[node.type]?.icon ?? ""} />
                </span>
                <span>
                  <b>{node.name}</b>
                  <small>{types[node.type]?.label}</small>
                </span>
              </div>
            </div>
          ))}
        </div>
        {t.needs?.includes("ai") && <p className="pageNote">Uses FlowPilot AI: each enquiry is one AI call (two for sales leads) from your monthly allowance.</p>}
        {t.needs?.includes("google") && <p className="pageNote">Needs a connected Google account (Connections page) and the link to your sheet.</p>}
        <FormError error={create.error} />
        <div className="formActions">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          {canEdit ? (
            <Button onClick={() => create.mutate({ template_key: t.key })} disabled={create.isPending}>
              {create.isPending ? "Creating…" : "Use this template"} <ArrowRight />
            </Button>
          ) : (
            <small>Viewers can browse templates; an editor or admin can use them.</small>
          )}
        </div>
      </div>
    </div>
  );
}

export function Templates() {
  const [params, setParams] = useSearchParams();
  const { base } = useWs();
  const templates = useTemplates();
  const nodeTypes = useNodeTypes();
  const ws = useQuery({ queryKey: ["workspace", base], queryFn: () => api<Workspace>(base), enabled: !!base });
  const types = useMemo(() => Object.fromEntries((nodeTypes.data ?? []).map((n) => [n.type, n])), [nodeTypes.data]);
  const goals = ws.data?.goals ?? [];
  const open = templates.data?.find((t) => t.key === params.get("open"));

  const list = templates.data ?? [];
  const suggested = list.filter((t) => t.goals.some((g) => goals.includes(g)));
  const categories = [...new Set(list.map((t) => t.category))];

  const card = (t: Template) => (
    <button key={t.key} className="panel templateCard" onClick={() => setParams({ open: t.key })}>
      <span className="templateCat">
        <LayoutTemplate /> {t.category}
      </span>
      <b>{t.name}</b>
      <small>{t.description}</small>
      <span className="metaTag">{t.apps.join(" · ")}</span>
    </button>
  );

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Templates</h1>
          <p>Ready-made workflows that run for real once published. Every step can be changed.</p>
        </div>
      </div>
      {templates.isLoading && <p className="emptyNote">Loading templates…</p>}
      {suggested.length > 0 && (
        <section className="templateSection">
          <h2>
            <Sparkles /> Suggested for you
          </h2>
          <div className="templateGrid">{suggested.map(card)}</div>
        </section>
      )}
      {categories.map((c) => (
        <section className="templateSection" key={c}>
          <h2>{c}</h2>
          <div className="templateGrid">{list.filter((t) => t.category === c).map(card)}</div>
        </section>
      ))}
      {open && <TemplatePreview t={open} types={types} onClose={() => setParams({})} />}
    </>
  );
}
