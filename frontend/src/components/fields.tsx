import { Plus, Trash2 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import type { FieldSpec } from "@/lib/api";
import { useConnections } from "@/lib/queries";

type Config = Record<string, unknown>;

export function visible(field: FieldSpec, config: Config): boolean {
  if (!field.show_if) return true;
  return Object.entries(field.show_if).every(([k, want]) => {
    const v = String(config[k] ?? "");
    return Array.isArray(want) ? want.includes(v) : v === want;
  });
}

type Pair = { key: string; value: string };
type Rule = { left: string; operator: string; right: string };

function KeyValue({ value, onChange, keyLabel }: { value: Pair[]; onChange: (v: Pair[]) => void; keyLabel?: string }) {
  const rows = value.length ? value : [{ key: "", value: "" }];
  const set = (i: number, patch: Partial<Pair>) => onChange(rows.map((r, j) => (i === j ? { ...r, ...patch } : r)));
  return (
    <div className="kvList">
      {rows.map((r, i) => (
        <div className="kvRow" key={i}>
          <input aria-label={keyLabel ?? "Name"} placeholder={keyLabel ?? "Name"} value={r.key} onChange={(e) => set(i, { key: e.target.value })} />
          <input aria-label="Value" placeholder="Value or {{ variable }}" value={String(r.value ?? "")} onChange={(e) => set(i, { value: e.target.value })} className="mono" />
          <button type="button" className="iconButton" aria-label="Remove" onClick={() => onChange(rows.filter((_, j) => j !== i))}>
            <Trash2 />
          </button>
        </div>
      ))}
      <button type="button" className="addLink" onClick={() => onChange([...rows, { key: "", value: "" }])}>
        <Plus /> Add
      </button>
    </div>
  );
}

function Rules({ value, onChange, operators }: { value: Rule[]; onChange: (v: Rule[]) => void; operators: FieldSpec["operators"] }) {
  const rows = value.length ? value : [{ left: "", operator: "equals", right: "" }];
  const set = (i: number, patch: Partial<Rule>) => onChange(rows.map((r, j) => (i === j ? { ...r, ...patch } : r)));
  return (
    <div className="kvList">
      {rows.map((r, i) => (
        <div className="ruleRow" key={i}>
          <input aria-label="Value to check" placeholder="{{ trigger.body.amount }}" value={String(r.left ?? "")} onChange={(e) => set(i, { left: e.target.value })} className="mono" />
          <select aria-label="Comparison" value={r.operator} onChange={(e) => set(i, { operator: e.target.value })}>
            {operators?.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          {!["is_empty", "is_not_empty"].includes(r.operator) && (
            <input aria-label="Compare with" placeholder="5000" value={String(r.right ?? "")} onChange={(e) => set(i, { right: e.target.value })} className="mono" />
          )}
          <button type="button" className="iconButton" aria-label="Remove rule" onClick={() => onChange(rows.filter((_, j) => j !== i))}>
            <Trash2 />
          </button>
        </div>
      ))}
      <button type="button" className="addLink" onClick={() => onChange([...rows, { left: "", operator: "equals", right: "" }])}>
        <Plus /> Add rule
      </button>
    </div>
  );
}

function ConnectionPicker({ value, onChange, provider }: { value: string; onChange: (v: string) => void; provider?: string }) {
  const conns = useConnections();
  const navigate = useNavigate();
  const items = (conns.data?.items ?? []).filter((c) => !provider || c.provider === provider);
  if (conns.data && items.length === 0)
    return (
      <div className="hint warn">
        {provider === "slack" ? "No Slack channel connected yet." : "No Google account connected yet."}{" "}
        <button type="button" className="linkButton" onClick={() => navigate("/connections")}>
          Connect one
        </button>
      </div>
    );
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{provider === "slack" ? "Choose a channel…" : "Choose an account…"}</option>
      {items.map((c) => (
        <option key={c.id} value={c.id}>
          {c.account}
          {c.status === "broken" ? " (needs reconnecting)" : ""}
        </option>
      ))}
    </select>
  );
}

export function Field({ field, value, onChange, disabled, picker }: {
  field: FieldSpec;
  value: unknown;
  onChange: (v: unknown) => void;
  disabled?: boolean;
  /** Shown beside text fields that accept {{ data }}: inserts the picked value at the end. */
  picker?: (insert: (text: string) => void) => React.ReactNode;
}) {
  const id = `f-${field.key}`;
  let input: React.ReactNode;
  switch (field.kind) {
    case "textarea":
    case "json":
      input = (
        <textarea id={id} rows={field.rows ?? (field.kind === "json" ? 8 : 4)} value={String(value ?? "")} placeholder={field.placeholder}
          onChange={(e) => onChange(e.target.value)} className={field.kind === "json" || field.template ? "mono" : ""} disabled={disabled} />
      ); // prettier-ignore
      break;
    case "number":
      input = (
        <input id={id} type="number" min={field.min} max={field.max} value={value === undefined || value === null ? "" : String(value)}
          onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))} disabled={disabled} />
      ); // prettier-ignore
      break;
    case "time":
      input = <input id={id} type="time" value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} disabled={disabled} />;
      break;
    case "select":
      input = (
        <select id={id} value={String(value ?? "")} onChange={(e) => {
          const opt = field.options?.find((o) => String(o.value) === e.target.value);
          onChange(opt ? opt.value : e.target.value);
        }} disabled={disabled}>
          {field.options?.map((o) => (
            <option key={String(o.value)} value={String(o.value)}>
              {o.label}
            </option>
          ))}
        </select>
      ); // prettier-ignore
      break;
    case "multiselect": {
      const list = Array.isArray(value) ? (value as string[]) : [];
      input = (
        <div className="chipRow">
          {field.options?.map((o) => {
            const on = list.includes(String(o.value));
            return (
              <button type="button" key={String(o.value)} className={on ? "chip on" : "chip"} aria-pressed={on} disabled={disabled}
                onClick={() => onChange(on ? list.filter((x) => x !== o.value) : [...list, String(o.value)])}>
                {o.label}
              </button>
            ); // prettier-ignore
          })}
        </div>
      );
      break;
    }
    case "toggle":
      input = (
        <label className="switch">
          <input id={id} type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} disabled={disabled} />
          <span />
        </label>
      );
      break;
    case "keyvalue":
      input = <KeyValue value={(value as Pair[]) ?? []} onChange={onChange} keyLabel={field.key_label} />;
      break;
    case "rules":
      input = <Rules value={(value as Rule[]) ?? []} onChange={onChange} operators={field.operators} />;
      break;
    case "connection":
      input = <ConnectionPicker value={String(value ?? "")} onChange={onChange} provider={field.provider} />;
      break;
    default:
      input = (
        <input id={id} value={String(value ?? "")} placeholder={field.placeholder} onChange={(e) => onChange(e.target.value)}
          className={field.template ? "mono" : ""} disabled={disabled} />
      ); // prettier-ignore
  }
  return (
    <div className={`field kind-${field.kind}`}>
      <div className="fieldLabelRow">
        <label htmlFor={id}>
          {field.label}
          {field.required && <span className="req"> *</span>}
        </label>
        {picker && field.template && !disabled && ["text", "textarea", "json", undefined].includes(field.kind as string) &&
          picker((text) => onChange(`${String(value ?? "")}${String(value ?? "").length && !String(value).endsWith(" ") ? " " : ""}${text}`))}
      </div>
      {input}
      {field.help && <small className="fieldHelp">{field.help}</small>}
    </div>
  );
}
