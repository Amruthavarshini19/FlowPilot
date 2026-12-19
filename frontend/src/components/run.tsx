import {
  AlertTriangle,
  ShieldCheck,
  Ban,
  Braces,
  Check,
  Clock3,
  Code2,
  Filter,
  GitBranch,
  Hourglass,
  Loader2,
  Mail,
  Pause,
  Play,
  RefreshCcw,
  Repeat,
  Timer,
  ScanText,
  AlignLeft,
  Tags,
  Webhook,
  X,
} from "lucide-react";
import { Badge, BrandLogo } from "@/components/ui";
import type { RunStatus, StepStatus, WorkflowStatus } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

const RUN_LABEL: Record<RunStatus | StepStatus, string> = {
  queued: "Queued",
  running: "Running",
  waiting: "Waiting",
  retrying: "Retrying",
  succeeded: "Succeeded",
  failed: "Failed",
  unknown: "Unknown outcome",
  cancelled: "Cancelled",
  timed_out: "Timed out",
  skipped: "Skipped",
};

const RUN_TONE: Record<RunStatus | StepStatus, string> = {
  queued: "neutral",
  running: "info",
  waiting: "info",
  retrying: "warning",
  succeeded: "success",
  failed: "error",
  unknown: "unknown",
  cancelled: "neutral",
  timed_out: "error",
  skipped: "neutral",
};

export function StatusIcon({ status }: { status: RunStatus | StepStatus }) {
  switch (status) {
    case "succeeded":
      return <Check />;
    case "failed":
    case "timed_out":
      return <X />;
    case "unknown":
      return <AlertTriangle />;
    case "retrying":
      return <RefreshCcw />;
    case "waiting":
      return <Hourglass />;
    case "running":
    case "queued":
      return <Loader2 className="spin" />;
    case "cancelled":
      return <Ban />;
    default:
      return <Pause />;
  }
}

export function RunStatusBadge({ status }: { status: RunStatus | StepStatus }) {
  return (
    <Badge tone={RUN_TONE[status]}>
      <StatusIcon status={status} /> {RUN_LABEL[status]}
    </Badge>
  );
}

export const statusLabel = (s: RunStatus | StepStatus) => RUN_LABEL[s];

export function WorkflowStatusBadge({ status }: { status: WorkflowStatus }) {
  const map = { active: ["success", "Live"], paused: ["warning", "Paused"], draft: ["neutral", "Draft"] } as const;
  const [tone, label] = map[status];
  return <Badge tone={tone}>{label}</Badge>;
}

export function NodeIcon({ icon }: { icon: string }) {
  switch (icon) {
    case "webhook":
      return <Webhook />;
    case "clock":
      return <Clock3 />;
    case "play":
      return <Play />;
    case "mail":
      return <Mail />;
    case "code":
      return <Code2 />;
    case "branch":
      return <GitBranch />;
    case "filter":
      return <Filter />;
    case "hourglass":
      return <Hourglass />;
    case "repeat":
      return <Repeat />;
    case "braces":
      return <Braces />;
    case "sheets":
      return <BrandLogo name="Google Sheets" />;
    case "slack":
      return <BrandLogo name="Slack" />;
    case "approval":
      return <ShieldCheck />;
    case "tags":
      return <Tags />;
    case "text":
      return <AlignLeft />;
    case "scan":
      return <ScanText />;
    default:
      return <Timer />;
  }
}

export const TRIGGER_LABEL: Record<string, string> = { webhook: "Webhook", schedule: "Schedule", manual: "Manual" };

export const HANDLE_LABEL: Record<string, string> = {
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

export function duration(ms: number | null | undefined): string {
  if (ms == null) return "–";
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  const m = Math.floor(ms / 60_000);
  if (m < 60) return `${m} min ${Math.round((ms % 60_000) / 1000)} s`;
  const h = Math.floor(m / 60);
  return h < 48 ? `${h} h ${m % 60} min` : `${Math.round(h / 24)} days`;
}

export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "never";
  const s = Math.round((now - new Date(iso).getTime()) / 1000);
  if (s < 0) return `in ${until(iso, now)}`;
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86_400) return `${Math.round(s / 3600)} h ago`;
  return formatDateTime(iso);
}

export function until(iso: string, now = Date.now()): string {
  const s = Math.max(Math.round((new Date(iso).getTime() - now) / 1000), 0);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.round(s / 60)} min`;
  if (s < 86_400) return `${Math.round(s / 3600)} h`;
  return `${Math.round(s / 86_400)} days`;
}

export function Json({ value }: { value: unknown }) {
  if (value === undefined || value === null) return <pre className="jsonBlock muted">Nothing</pre>;
  return <pre className="jsonBlock">{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</pre>;
}
