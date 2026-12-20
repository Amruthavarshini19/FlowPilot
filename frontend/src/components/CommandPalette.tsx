import { useEffect, useMemo, useRef, useState } from "react";
import { Activity, ArrowRight, LayoutTemplate, Search, User, Workflow } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { RunStatusBadge, WorkflowStatusBadge, ago } from "@/components/run";
import { api, type RunSummary, type WorkflowStatus } from "@/lib/api";
import { useWs } from "@/lib/queries";

type SearchResult = {
  workflows: Array<{ id: string; name: string; status: WorkflowStatus; trigger_type: string | null }>;
  runs: RunSummary[];
  people: Array<{ name: string; email: string; role: string }>;
  templates: Array<{ key: string; name: string; category: string | null }>;
};

type Item = { id: string; group: string; label: string; sub?: React.ReactNode; icon: React.ReactNode; go: () => void };

const PAGES: Array<[string, string, string[]]> = [
  ["Dashboard", "/dashboard", ["home", "overview"]],
  ["Workflows", "/workflows", ["automations", "flows"]],
  ["Create a workflow", "/workflows?new=1", ["new", "build", "ai", "draft"]],
  ["Templates", "/templates", ["examples", "starter"]],
  ["Runs", "/runs", ["history", "logs", "failed"]],
  ["Runs that need attention", "/runs?tab=attention", ["failed", "errors", "problems"]],
  ["Approvals", "/approvals", ["requests", "decide"]],
  ["Connections", "/connections", ["apps", "google", "slack", "secrets", "integrations", "ai"]],
  ["Team", "/team", ["members", "invite", "people", "roles"]],
  ["Audit log", "/audit", ["history", "who did what"]],
  ["Usage & plan", "/billing", ["billing", "limits", "upgrade", "pricing"]],
  ["Settings", "/settings", ["profile", "password", "security", "workspace", "alerts"]],
];

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** Ctrl/⌘ K: jump to any page, workflow, run (by id or by what was in it), person or template. */
export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const { base, isAdmin } = useWs();
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const term = useDebounced(q.trim(), 180);
  const results = useQuery({
    queryKey: ["search", base, term],
    queryFn: () => api<SearchResult>(`${base}/search?q=${encodeURIComponent(term)}`),
    enabled: open && !!base && term.length >= 2,
    staleTime: 10_000,
  });

  useEffect(() => {
    if (open) {
      setQ("");
      setActive(0);
      setTimeout(() => input.current?.focus(), 0);
    }
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const go = (path: string) => () => {
      onClose();
      navigate(path);
    };
    const ql = q.trim().toLowerCase();
    const pages = PAGES.filter(([label, path, words]) => (path !== "/audit" || isAdmin) && (!ql || label.toLowerCase().includes(ql) || words.some((w) => w.includes(ql))))
      .slice(0, ql ? 4 : 6)
      .map(([label, path]) => ({ id: `p:${path}`, group: "Go to", label, icon: <ArrowRight />, go: go(path) })); // prettier-ignore
    const r = term.length >= 2 && term === q.trim() ? results.data : undefined;
    return [
      ...(r?.workflows ?? []).map((w) => ({ id: `w:${w.id}`, group: "Workflows", label: w.name, sub: <WorkflowStatusBadge status={w.status} />, icon: <Workflow />, go: go(`/workflows/${w.id}`) })),
      ...(r?.runs ?? []).map((x) => ({ id: `r:${x.id}`, group: "Runs", label: `${x.short_id} · ${x.workflow_name}`, sub: <><RunStatusBadge status={x.status} /> {ago(x.created_at)}</>, icon: <Activity />, go: go(`/runs/${x.short_id}`) })),
      ...(r?.templates ?? []).map((t) => ({ id: `t:${t.key}`, group: "Templates", label: t.name, sub: t.category, icon: <LayoutTemplate />, go: go(`/templates?open=${t.key}`) })),
      ...(r?.people ?? []).map((p) => ({ id: `u:${p.email}`, group: "People", label: p.name, sub: `${p.email} · ${p.role}`, icon: <User />, go: go("/team") })),
      ...pages,
    ]; // prettier-ignore
  }, [q, term, results.data, navigate, onClose, isAdmin]);

  useEffect(() => setActive(0), [items.length]);
  if (!open) return null;

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(items.length - 1, a + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(0, a - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      items[active]?.go();
    } else if (e.key === "Escape") {
      onClose();
    }
  };

  let lastGroup = "";
  return (
    <div className="modalWrap palette" role="dialog" aria-modal="true" aria-label="Search" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="paletteBox">
        <div className="paletteInput">
          <Search />
          <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder="Search workflows, run IDs, customer names, people, templates…"
            aria-label="Search" aria-activedescendant={items[active]?.id} /> {/* prettier-ignore */}
          <kbd>Esc</kbd>
        </div>
        <div className="paletteList" role="listbox">
          {items.map((it, i) => {
            const header = it.group !== lastGroup ? it.group : null;
            lastGroup = it.group;
            return (
              <div key={it.id}>
                {header && <label>{header}</label>}
                <button id={it.id} role="option" aria-selected={i === active} className={i === active ? "active" : ""} onMouseEnter={() => setActive(i)} onClick={it.go}>
                  {it.icon}
                  <span>{it.label}</span>
                  {it.sub && <small>{it.sub}</small>}
                </button>
              </div>
            );
          })}
          {term.length >= 2 && results.isFetching && <p className="paletteNote">Searching…</p>}
          {term.length >= 2 && !results.isFetching && results.data && items.every((i) => i.group === "Go to") && (
            <p className="paletteNote">Nothing matches “{term}” in workflows, runs from the last 90 days, people or templates.</p>
          )}
          {q.trim().length < 2 && <p className="paletteNote">Tip: paste a run ID like run_68067DF6, or type a customer's name or order number to find the runs it started.</p>}
        </div>
        <div className="paletteFoot">
          <span>
            <kbd>↑</kbd>
            <kbd>↓</kbd> to move
          </span>
          <span>
            <kbd>Enter</kbd> to open
          </span>
        </div>
      </div>
    </div>
  );
}
