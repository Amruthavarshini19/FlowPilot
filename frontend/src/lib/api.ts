/**
 * Thin fetch wrapper for the FlowPilot API.
 * In development Vite proxies /api to the FastAPI server (see vite.config.ts),
 * so the browser always talks to its own origin and the login cookies just work.
 */
export const API_BASE = import.meta.env.VITE_API_BASE ?? "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
  ) {
    super(message);
  }
  /** Field-level messages from a 422 response, keyed by field name. */
  get fieldErrors(): Record<string, string> {
    if (this.code !== "validation_error" || !Array.isArray(this.details)) return {};
    return Object.fromEntries(
      (this.details as Array<{ field: string; message: string }>).map((d) => [
        d.field,
        d.message.replace(/^Value error, /, ""),
      ]),
    );
  }
  get retryAfter(): number | undefined {
    const d = this.details as { retry_after?: number } | undefined;
    return d?.retry_after;
  }
}

type Options = Omit<RequestInit, "body"> & { body?: unknown };

// One refresh at a time, shared by every request that hit an expired login token.
let refreshing: Promise<boolean> | null = null;

export function refreshSession(): Promise<boolean> {
  refreshing ??= fetch(`${API_BASE}/auth/refresh`, { method: "POST", credentials: "include" })
    .then(async (res) => {
      if (res.ok) return true;
      // Another tab refreshed a moment ago; its new cookie is already in place.
      const body = await res.json().catch(() => null);
      return body?.error?.code === "refresh_race";
    })
    .catch(() => false)
    .finally(() => {
      setTimeout(() => (refreshing = null), 0);
    });
  return refreshing;
}

async function send(path: string, { body, headers, ...init }: Options): Promise<Response> {
  return fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    credentials: "include",
  });
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  let res = await send(path, options);
  if (res.status === 401 && !path.startsWith("/auth/") && (await refreshSession())) {
    res = await send(path, options);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error ?? {};
    throw new ApiError(
      res.status,
      err.code ?? "http_error",
      err.message ?? res.statusText,
      err.details,
    );
  }
  return data as T;
}

// ---- Types shared with the backend (app/schemas/account.py) ------------------------

export type Role = "admin" | "editor" | "viewer";
export type Plan = "starter" | "pro" | "business";

export type User = {
  id: string;
  email: string;
  name: string;
  email_verified: boolean;
  timezone: string;
  auth_provider: string;
  created_at: string;
};

export type WorkspaceSummary = { id: string; name: string; plan: Plan; role: Role };
export type Me = { user: User; workspaces: WorkspaceSummary[] };

export type Workspace = {
  id: string;
  name: string;
  plan: Plan;
  timezone: string;
  team_size: string | null;
  goals: string[];
  apps: string[];
  gstin: string | null;
  billing_address: string | null;
  created_at: string;
  role: Role;
};

export type Member = {
  user_id: string;
  name: string;
  email: string;
  role: Role;
  status: "active" | "invited";
  joined_at: string;
};

export type Health = {
  status: "ok" | "degraded";
  version: string;
  checks: Record<string, "ok" | "error">;
};

// ---- Workflows and runs (backend/app/api/v1/workflows.py, runs.py) -------------------------

export type RunStatus =
  | "queued"
  | "running"
  | "waiting"
  | "retrying"
  | "succeeded"
  | "failed"
  | "unknown"
  | "cancelled"
  | "timed_out";
export type StepStatus =
  | "running"
  | "waiting"
  | "retrying"
  | "succeeded"
  | "failed"
  | "skipped"
  | "unknown"
  | "cancelled";
export type WorkflowStatus = "draft" | "active" | "paused";

export type FieldKind =
  | "text"
  | "textarea"
  | "number"
  | "select"
  | "multiselect"
  | "toggle"
  | "time"
  | "json"
  | "keyvalue"
  | "rules"
  | "connection";

export type FieldSpec = {
  key: string;
  label: string;
  kind: FieldKind;
  help?: string;
  placeholder?: string;
  required?: boolean;
  template?: boolean;
  options?: Array<{ value: string | number; label: string }>;
  operators?: Array<{ value: string; label: string }>;
  show_if?: Record<string, string | string[]>;
  min?: number;
  max?: number;
  rows?: number;
  provider?: string;
  key_label?: string;
  advanced?: boolean;
};

export type Variable = { path: string; example: unknown; filter?: string };
export type Variables = {
  trigger: Variable[];
  steps: Array<{ id: string; name: string; fields: Variable[] }>;
  general: Variable[];
  from_run: string | null;
  has_sample: boolean;
};
export type StepTest = {
  ok: boolean;
  step: { id: string; name: string };
  used: { trigger: string; steps_from_run: string | null };
  input?: unknown;
  output?: unknown;
  handle?: string | null;
  error?: { code: string; message: string; kind: string };
  duration_ms: number;
};

export type NodeTypeInfo = {
  type: string;
  label: string;
  category: "trigger" | "action" | "logic" | "data" | "ai";
  description: string;
  icon: string;
  handles: string[];
  dynamic_handles?: { from: string; extra: string[] } | null;
  fields: FieldSpec[];
  defaults: Record<string, unknown>;
};

export type FlowNode = {
  id: string;
  type: string;
  name: string;
  config: Record<string, unknown>;
  position?: { x: number; y: number } | null;
};
export type FlowEdge = { source: string; target: string; handle: string };
export type Definition = { nodes: FlowNode[]; edges: FlowEdge[] };
export type Issue = {
  message: string;
  node_id: string | null;
  kind?: "structure" | "settings" | "missing";
};

export type WorkflowSummary = {
  id: string;
  name: string;
  description: string | null;
  status: WorkflowStatus;
  trigger_type: string | null;
  template_key: string | null;
  active_version: number | null;
  next_run_at: string | null;
  last_run_at: string | null;
  created_at: string;
  updated_at: string;
  runs_7d?: number;
  success_rate_7d?: number | null;
  attention?: number;
  last_failure_at?: string | null;
  last_status?: string | null;
  health?: "healthy" | "unsteady" | "failing" | "attention" | "idle";
};

export type WorkflowDetail = WorkflowSummary & {
  draft_definition: Definition;
  has_unpublished_changes: boolean;
  issues: Issue[];
  webhook_url: string;
  listening: boolean;
  listen_until: string | null;
  sample_input: { body?: unknown } | null;
  versions: Array<{ number: number; note: string | null; created_at: string; active: boolean }>;
};

export type Template = {
  key: string;
  name: string;
  category: string;
  use_case: string;
  description: string;
  apps: string[];
  goals: string[];
  needs?: string[];
  sample_input: unknown;
  definition: Definition;
};

export type StepError = {
  code: string;
  message: string;
  kind: "retryable" | "permanent" | "unknown";
  details?: Record<string, unknown>;
};

export type RunSummary = {
  id: string;
  short_id: string;
  workflow_id: string;
  workflow_name: string;
  status: RunStatus;
  trigger_type: string;
  is_test: boolean;
  version: number | null;
  needs_attention: boolean;
  attention_reason: string | null;
  error: (StepError & { step?: string; node_id?: string }) | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  next_wake_at: string | null;
  replay_of: string | null;
};

export type StepRecord = {
  id: string;
  node_id: string;
  node_type: string;
  name: string;
  item_index: number | null;
  status: StepStatus;
  handle: string | null;
  input: unknown;
  output: unknown;
  error: StepError | null;
  attempts: Array<{
    number: number;
    status: string;
    error: StepError | null;
    wait_seconds: number | null;
    started_at: string;
    finished_at: string | null;
  }>;
  next_attempt_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
};

export type FixChange = {
  node_id: string;
  step_name: string;
  field: string;
  field_label: string;
  old: unknown;
  new: unknown;
  why: string;
};
export type Explanation = {
  cause: string;
  fix: string;
  category: string;
  category_label: string;
  retry_will_help: boolean;
  change: FixChange | null;
  step: { id: string; name: string } | null;
  model?: string;
  applied?: { by: string; new_run: string; published?: boolean };
};
export type AiStatus = {
  used: number;
  limit: number;
  configured: boolean;
  model: string;
  check?: { configured: boolean; ok: boolean; message: string; model?: string };
};
export type RunDetail = RunSummary & {
  input: Record<string, unknown>;
  definition: Definition;
  steps: StepRecord[];
  explanation: Explanation | null;
};
export type RunPage = { items: RunSummary[]; next_before: string | null };

export type Stats = {
  days: number;
  runs: { total: number; succeeded: number; failed: number; success_rate: number | null };
  previous: { total: number; succeeded: number; failed: number; success_rate: number | null };
  needs_attention: number;
  active_workflows: number;
  total_workflows: number;
  series: Array<{ date: string; label: string; runs: number; failed: number }>;
  attention: RunSummary[];
  recent: RunSummary[];
  duration: { median_seconds: number | null; p95_seconds: number | null };
  by_workflow: Array<{
    id: string;
    name: string;
    status: WorkflowStatus;
    runs: number;
    succeeded: number;
    failed: number;
    success_rate: number | null;
    median_seconds: number | null;
    last_run_at: string;
  }>;
  ai_calls: number;
  impact: {
    tasks: number;
    minutes_saved: number;
    hours_saved: number;
    by_type: Record<string, number>;
    how: string;
  };
};

export type ConnectionInfo = {
  id: string;
  provider: string;
  account: string;
  status: "healthy" | "broken";
  scopes: string[];
  last_checked_at: string | null;
  last_used_at: string | null;
  last_error: string | null;
  connected_at: string;
};
export type ConnectionList = {
  items: ConnectionInfo[];
  providers: { google: { configured: boolean; redirect_uri: string } };
};

export const TERMINAL: RunStatus[] = ["succeeded", "failed", "unknown", "cancelled", "timed_out"];

// ---- Phase 4: team, approvals, audit, alerts -------------------------------------------

export type Invitation = {
  id: string;
  email: string;
  role: Role;
  status: "pending" | "expired" | "accepted" | "revoked";
  created_at: string;
  last_sent_at: string;
  expires_at: string;
};
export type InvitePreview = {
  workspace_name: string;
  email: string;
  role: Role;
  invited_by: string | null;
  status: Invitation["status"];
  has_account: boolean;
};

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | "cancelled";
export type ApprovalItem = {
  id: string;
  title: string;
  details: string;
  workflow_name: string;
  run_id: string | null;
  status: ApprovalStatus;
  approver_email: string;
  backup_email: string | null;
  escalated: boolean;
  requested_at: string;
  expires_at: string;
  decided_at: string | null;
  decided_by: string | null;
  decided_via: string | null;
  comment: string | null;
  is_test: boolean;
  can_decide: boolean;
  you?: string;
};
export type ApprovalInbox = { items: ApprovalItem[]; pending_for_me: number };

export type AuditItem = {
  id: string;
  created_at: string;
  action: string;
  actor: { id: string; name: string; email: string } | null;
  object_type: string | null;
  object_id: string | null;
  summary: Record<string, unknown>;
  ip: string | null;
};
export type AuditPage = { items: AuditItem[]; next_before: string | null };
export type AlertSettings = {
  email_admins: boolean;
  slack_connection_id: string | null;
  weekly_summary?: boolean;
};

export type Meter = {
  used: number;
  limit: number | null;
  percent: number | null;
  state: "ok" | "warning" | "full";
};
export type PlanInfo = {
  key: string;
  label: string;
  price_paise: number;
  gst_paise: number;
  total_paise: number;
  runs: number;
  active_workflows: number | null;
  seats: number;
  ai_calls: number;
  retention_days: number;
};
export type Usage = {
  plan: PlanInfo;
  period: { start: string; end: string; label: string };
  meters: { runs: Meter; active_workflows: Meter; seats: Meter; ai_calls: Meter };
  daily_runs: Array<{ date: string; runs: number }>;
  plans: PlanInfo[];
  /** End of the period paid for through Razorpay (null on Starter or a plan set directly). */
  paid_until: string | null;
  payments: { enabled: boolean; test_mode: boolean | null };
};
export type Payment = {
  id: string;
  receipt: string;
  plan: string;
  status: "created" | "paid" | "failed";
  amount_paise: number;
  gst_paise: number;
  total_paise: number;
  test_mode: boolean;
  order_id: string | null;
  payment_id: string | null;
  method: string | null;
  failure_reason: string | null;
  created_at: string;
  paid_at: string | null;
  period_start: string | null;
  period_end: string | null;
};
export type CheckoutOrder = {
  payment: Payment;
  checkout: {
    key: string;
    order_id: string;
    amount: number;
    currency: string;
    name: string;
    description: string;
    prefill: { name: string; email: string };
    notes: Record<string, string>;
  };
};
