import { useState } from "react";
import { Braces } from "lucide-react";
import type { Variable, Variables } from "@/lib/api";
import { useDismiss } from "@/lib/useDismiss";

function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "(empty)";
  return typeof v === "string" ? v : JSON.stringify(v);
}

/** "Insert data": pick a value from the trigger's sample or an earlier step's real output. */
export function VariablePicker({ vars, before, onPick }: { vars: Variables | undefined; before: Set<string>; onPick: (text: string) => void }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const ref = useDismiss(open, () => setOpen(false));
  if (!vars) return null;
  const groups: Array<[string, Variable[]]> = [
    ["From the trigger", vars.trigger],
    ...vars.steps.filter((s) => before.has(s.id) && s.fields.length).map((s) => [`From “${s.name}”`, s.fields] as [string, Variable[]]),
    ["Always available", vars.general],
  ];
  const ql = q.trim().toLowerCase();
  const pick = (v: Variable) => {
    onPick(`{{ ${v.path}${v.filter ? ` | ${v.filter}` : ""} }}`);
    setOpen(false);
  };
  return (
    <div className="menuAnchor varPicker" ref={ref}>
      <button type="button" className="linkButton" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <Braces /> Insert data
      </button>
      {open && (
        <div className="menu varMenu" role="menu">
          <input autoFocus placeholder="Find a field…" value={q} onChange={(e) => setQ(e.target.value)} />
          {!vars.has_sample && vars.trigger.length === 0 && (
            <p className="varNote">No sample data yet. Use “Listen for a test event” on the trigger, or run a test, and the real fields appear here.</p>
          )}
          {groups.map(([title, list]) => {
            const items = list.filter((v) => !ql || v.path.toLowerCase().includes(ql) || show(v.example).toLowerCase().includes(ql));
            if (!items.length) return null;
            return (
              <div key={title}>
                <label>{title}</label>
                {items.map((v) => (
                  <button type="button" role="menuitem" key={v.path} onClick={() => pick(v)} title={`{{ ${v.path} }}`}>
                    <code>{v.path.replace(/^trigger\.body\.|^steps\.[^.]+\./, "")}</code>
                    <small>{show(v.example)}</small>
                  </button>
                ))}
              </div>
            );
          })}
          {vars.from_run && <p className="varNote">Examples come from {vars.from_run}.</p>}
        </div>
      )}
    </div>
  );
}
