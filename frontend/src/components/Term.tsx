import { useId, useState } from "react";
import { HelpCircle } from "lucide-react";

/** Plain-language meanings for the few technical words FlowPilot can't avoid. */
export const TERMS: Record<string, string> = {
  webhook: "A web address that other apps (your website form, a payment app) send data to. Each request starts this workflow.",
  trigger: "The event that starts a workflow: a webhook, a schedule, or you clicking Run.",
  "test run": "Runs your draft with sample data. Emails go only to you, marked [TEST]; nothing else is sent unless a step says so.",
  publish: "Switches the workflow on with exactly these settings. Later edits stay a draft until you publish again.",
  replay: "Runs the same input again on the current version, usually after fixing what went wrong.",
  retry: "If a step fails for a temporary reason (an app was busy), FlowPilot tries again after a short wait.",
  "unknown outcome": "The step may or may not have done its work (for example the app didn't answer). FlowPilot won't repeat it automatically, so nothing is sent twice. Check the other app, then replay or mark handled.",
  "needs attention": "Runs that failed or have an unknown outcome and haven't been replayed or marked handled yet.",
  version: "Every publish saves a numbered version. Each run records which version it used, and you can roll back.",
  variable: "A value from earlier in the run, written like {{ trigger.body.name }}. FlowPilot fills it in when the step runs.",
  "idempotency key": "A field that makes each event unique (like an order id). If the same event arrives twice, it only runs once.",
  confidence: "How sure FlowPilot AI is, from 0 to 100%. Below your threshold, the item goes to Needs review instead of guessing.",
};

export function Term({ name, children }: { name: keyof typeof TERMS | string; children?: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const text = TERMS[name.toLowerCase()];
  if (!text) return <>{children ?? name}</>;
  return (
    <span className="term" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      {children ?? name}
      <button type="button" className="termIcon" aria-label={`What is “${name}”?`} aria-describedby={open ? id : undefined}
        onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onClick={() => setOpen((o) => !o)}>
        <HelpCircle />
      </button>
      {open && (
        <span role="tooltip" id={id} className="termTip">
          {text}
        </span>
      )}
    </span>
  ); // prettier-ignore
}
