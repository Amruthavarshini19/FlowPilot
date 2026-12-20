import type { RunDetail, StepRecord } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

/** One line per thing that happened in a run, in plain words, for the "What happened" summary. */
export type StoryLine = { text: string; tone: "ok" | "info" | "wait" | "bad" | "warn" };

type O = Record<string, unknown>;
const s = (v: unknown) => (v === null || v === undefined ? "" : String(v));

function who(body: O | undefined): string {
  if (!body || typeof body !== "object") return "";
  const c = body.customer as O | string | undefined;
  const name = s(body.name) || (typeof c === "object" ? s(c?.name) : s(c)) || s(body.email);
  const ref = s(body.order) || s(body.order_id) || s(body.invoice) || s(body.ticket) || s(body.id);
  return [name && `from ${name}`, ref && `(${ref})`].filter(Boolean).join(" ");
}

function host(url: unknown): string {
  try {
    return new URL(s(url)).host;
  } catch {
    return "an app";
  }
}

function line(st: StepRecord): StoryLine | null {
  const o = (st.output ?? {}) as O;
  const name = st.name;
  if (st.status === "failed") return { text: `${name} failed: ${st.error?.message ?? "see the step below"}`, tone: "bad" };
  if (st.status === "unknown") return { text: `${name}: may or may not have happened. Check before replaying.`, tone: "warn" };
  if (st.status === "retrying") return { text: `${name} hit a temporary problem and will try again`, tone: "warn" };
  if (st.status === "skipped" || st.status === "cancelled") return null;
  const waiting = st.status === "waiting";
  switch (st.node_type) {
    case "action.email": {
      const to = (o.to as string[] | undefined)?.join(", ");
      return { text: o.test_redirected ? `Emailed you instead of ${((o.test_redirected as O).to as string[] | undefined)?.join(", ")} (test run)` : `Emailed ${to}`, tone: "ok" };
    }
    case "action.slack":
      return o.skipped_in_test ? { text: "Would have posted to Slack (test runs don't post)", tone: "info" } : { text: `Posted to ${s(o.channel)} on Slack`, tone: "ok" };
    case "action.http":
      return o.skipped_in_test
        ? { text: `Would have sent data to ${host((o.request as O)?.url)} (test runs don't send)`, tone: "info" }
        : { text: `Called ${host((o.request as O)?.url)}: it answered ${s(o.status)}`, tone: "ok" };
    case "sheets.add_row":
      return o.skipped_in_test ? { text: "Would have added a sheet row (test run)", tone: "info" } : { text: `Added row ${s(o.row_number)} to “${s(o.tab)}”`, tone: "ok" };
    case "sheets.update_row":
      return { text: o.added ? `Added a new row to “${s(o.tab)}”` : `Updated row ${s(o.row_number)} in “${s(o.tab)}”`, tone: "ok" };
    case "sheets.find_row":
      return { text: o.found ? `Found it in the sheet (row ${s(o.row_number)})` : "Didn't find it in the sheet", tone: "info" };
    case "sheets.get_rows":
      return { text: `Read ${s(o.count)} rows from the sheet`, tone: "info" };
    case "ai.classify":
      return o.needs_review
        ? { text: `FlowPilot AI wasn't sure (${s(o.confidence)}% for ${s(o.label)}), so it went to review`, tone: "warn" }
        : { text: `FlowPilot AI sorted it as ${s(o.label)} (${s(o.confidence)}% sure)${o.urgency === "high" ? ", urgent" : ""}`, tone: "ok" };
    case "ai.summarize":
      return { text: `FlowPilot AI summarised it: “${s(o.summary).slice(0, 120)}${s(o.summary).length > 120 ? "…" : ""}”`, tone: "ok" };
    case "ai.extract": {
      const missing = (o.missing as string[] | undefined) ?? [];
      const found = Object.keys((o.fields as O) ?? {}).filter((k) => !missing.includes(k));
      return { text: `FlowPilot AI found ${found.join(", ") || "nothing"}${missing.length ? `; missing ${missing.join(", ")}` : ""}`, tone: missing.length ? "warn" : "ok" };
    }
    case "logic.condition":
      return { text: `${name}: ${o.result ? "yes" : "no"}`, tone: "info" };
    case "logic.filter":
      return o.passed ? null : { text: `Stopped here: ${s(o.stopped)}`, tone: "info" };
    case "logic.delay":
      return waiting && st.next_attempt_at ? { text: `Waiting until ${formatDateTime(st.next_attempt_at)}`, tone: "wait" } : { text: "Waited as planned", tone: "info" };
    case "logic.approval":
      if (waiting) return { text: `Waiting for ${s((st.input as O)?.approver) || "a decision"}`, tone: "wait" };
      return { text: o.decision === "expired" ? "Nobody decided in time" : `${s(o.decided_by)} ${s(o.decision)} it${o.comment ? `: “${s(o.comment)}”` : ""}`, tone: o.approved ? "ok" : "info" };
    case "logic.loop":
      return { text: `Went through ${s(o.total)} items (${s(o.succeeded)} done${Number(o.failed) ? `, ${s(o.failed)} failed` : ""})`, tone: Number(o.failed) ? "warn" : "ok" };
    default:
      return null; // data steps (set fields) only shape data; they aren't news
  }
}

export function runStory(r: RunDetail): StoryLine[] {
  const body = (r.input as O | undefined)?.body as O | undefined;
  const start =
    r.trigger_type === "schedule"
      ? "Started on schedule"
      : r.trigger_type === "manual"
        ? "Started by hand"
        : `A ${r.is_test ? "test event" : "request"} arrived ${who(body)}`.trim();
  const lines: StoryLine[] = [{ text: (r.is_test ? "Test run. " : "") + start, tone: "info" }];
  for (const st of r.steps) {
    if (st.item_index !== null || st.node_type.startsWith("trigger.")) continue; // loop items roll up into the loop line
    const l = line(st);
    if (l) lines.push(l);
  }
  if (r.status === "succeeded") lines.push({ text: "Finished", tone: "ok" });
  if (r.status === "cancelled") lines.push({ text: "Stopped by a person", tone: "info" });
  return lines;
}
