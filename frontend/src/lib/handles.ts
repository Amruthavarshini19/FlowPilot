import type { NodeTypeInfo } from "@/lib/api";

const FIXED: Record<string, string> = {
  next: "Then",
  true: "Yes",
  false: "No",
  each: "Each item",
  done: "After all items",
  found: "Found",
  not_found: "Not found",
  approved: "Approved",
  rejected: "Rejected",
  expired: "No decision",
  needs_review: "Needs review",
  complete: "All found",
  incomplete: "Something missing",
};

/** Same rule as the backend: "Sales lead" -> "sales_lead". */
export function handleKey(label: string): string {
  return (
    String(label)
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 40) || "other"
  );
}

type Pair = { key?: unknown; value?: unknown };

function dynamicLabels(t: NodeTypeInfo | undefined, config?: Record<string, unknown>): string[] {
  const dyn = t?.dynamic_handles;
  if (!dyn) return [];
  const list = (config?.[dyn.from] ?? t?.defaults?.[dyn.from]) as Pair[] | undefined;
  return (Array.isArray(list) ? list : []).map((p) => String(p?.key ?? "").trim()).filter(Boolean);
}

/** The exits a step has with its current settings (AI classify: one per label, plus Needs review). */
export function handlesFor(t: NodeTypeInfo | undefined, config?: Record<string, unknown>): string[] {
  if (!t) return ["next"];
  if (!t.dynamic_handles) return t.handles;
  const keys = dynamicLabels(t, config).map(handleKey);
  return [...new Set([...keys, ...t.dynamic_handles.extra])];
}

/** Words for an exit: the label as typed for AI classify, otherwise a fixed name. */
export function handleLabel(h: string, t?: NodeTypeInfo, config?: Record<string, unknown>): string {
  const typed = dynamicLabels(t, config).find((l) => handleKey(l) === h);
  if (typed) return typed;
  if (FIXED[h]) return FIXED[h];
  const s = h.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}
