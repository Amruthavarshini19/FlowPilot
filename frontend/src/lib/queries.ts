import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api,
  TERMINAL,
  type AiStatus,
  type Usage,
  type AlertSettings,
  type ApprovalInbox,
  type ConnectionList,
  type Invitation,
  type NodeTypeInfo,
  type RunDetail,
  type RunPage,
  type Stats,
  type Template,
  type WorkflowDetail,
  type WorkflowSummary,
} from "@/lib/api";
import { useLiveRun, useWorkspaceLive } from "@/lib/live";
import { useWorkspace } from "@/lib/session";

/** Base path for the current workspace's API. */
export function useWs() {
  const { workspace } = useWorkspace();
  return {
    ws: workspace,
    base: workspace ? `/workspaces/${workspace.id}` : "",
    canEdit: workspace?.role !== "viewer",
    isAdmin: workspace?.role === "admin",
  };
}

export function useWorkflows() {
  const { base } = useWs();
  return useQuery({ queryKey: ["workflows", base], queryFn: () => api<WorkflowSummary[]>(`${base}/workflows`), enabled: !!base });
}

export function useWorkflow(id: string | undefined) {
  const { base } = useWs();
  return useQuery({
    queryKey: ["workflow", base, id],
    queryFn: () => api<WorkflowDetail>(`${base}/workflows/${id}`),
    enabled: !!base && !!id,
    // While “listening for a test event”, check for the event's arrival.
    refetchInterval: (q) => (q.state.data?.listening ? 3000 : false),
  });
}

export function useNodeTypes() {
  const { base } = useWs();
  return useQuery({ queryKey: ["node-types", base], queryFn: () => api<NodeTypeInfo[]>(`${base}/node-types`), enabled: !!base, staleTime: Infinity });
}

export function useTemplates() {
  const { base } = useWs();
  return useQuery({ queryKey: ["templates", base], queryFn: () => api<Template[]>(`${base}/templates`), enabled: !!base, staleTime: Infinity });
}

export type RunFilters = { status?: string; attention?: boolean; workflow_id?: string; include_tests?: boolean };

export function useRuns(filters: RunFilters, limit = 50) {
  const { base } = useWs();
  const live = useWorkspaceLive();
  const params = new URLSearchParams({ limit: String(limit) });
  Object.entries(filters).forEach(([k, v]) => v !== undefined && v !== "" && params.set(k, String(v)));
  return useQuery({
    queryKey: ["runs", base, params.toString()],
    queryFn: () => api<RunPage>(`${base}/runs?${params}`),
    enabled: !!base,
    // Live updates refresh the list as runs change; polling is the fallback (and a slow safety net).
    refetchInterval: live ? 30000 : 4000,
  });
}

export function useRun(runId: string | undefined) {
  const { base } = useWs();
  const qc = useQueryClient();
  const cached = qc.getQueryData<RunDetail>(["run", base, runId]);
  // Each step is pushed the moment it changes. Polling only covers a dropped stream.
  const live = useLiveRun(base, runId, !!cached && TERMINAL.includes(cached.status));
  const query = useQuery({
    queryKey: ["run", base, runId],
    queryFn: () => api<RunDetail>(`${base}/runs/${runId}`),
    enabled: !!base && !!runId,
    refetchInterval: (q) => (q.state.data && TERMINAL.includes(q.state.data.status) ? false : live ? 20000 : 1500),
  });
  return Object.assign(query, { live });
}

export function useRunCounts() {
  const { base } = useWs();
  const live = useWorkspaceLive();
  return useQuery({
    queryKey: ["run-counts", base],
    queryFn: () => api<{ needs_attention: number; failed: number }>(`${base}/runs/counts`),
    enabled: !!base,
    refetchInterval: live ? 60000 : 15000,
  });
}

export function useStats(days: 7 | 30) {
  const { base } = useWs();
  const live = useWorkspaceLive();
  return useQuery({ queryKey: ["stats", base, days], queryFn: () => api<Stats>(`${base}/stats?days=${days}`), enabled: !!base, refetchInterval: live ? 60000 : 15000 });
}

export function useConnections() {
  const { base } = useWs();
  return useQuery({ queryKey: ["connections", base], queryFn: () => api<ConnectionList>(`${base}/connections`), enabled: !!base });
}

export function useApprovals(status: "pending" | "done" = "pending") {
  const { base } = useWs();
  const live = useWorkspaceLive();
  return useQuery({
    queryKey: ["approvals", base, status],
    queryFn: () => api<ApprovalInbox>(`${base}/approvals?status=${status}`),
    enabled: !!base,
    refetchInterval: live ? 30000 : 10000, // new requests arrive from running workflows
  });
}

export function useInvitations(enabled: boolean) {
  const { base } = useWs();
  return useQuery({ queryKey: ["invitations", base], queryFn: () => api<Invitation[]>(`${base}/invitations`), enabled: !!base && enabled });
}

export function useAlertSettings() {
  const { base } = useWs();
  return useQuery({ queryKey: ["alerts", base], queryFn: () => api<AlertSettings>(`${base}/alerts`), enabled: !!base });
}

export function useAiStatus(check = false) {
  const { base } = useWs();
  return useQuery({
    queryKey: ["ai-status", base, check],
    queryFn: () => api<AiStatus>(`${base}/ai/status${check ? "?check=true" : ""}`),
    enabled: !!base,
    staleTime: check ? 60_000 : 15_000,
  });
}

export function useUsage() {
  const { base } = useWs();
  return useQuery({ queryKey: ["usage", base], queryFn: () => api<Usage>(`${base}/usage`), enabled: !!base, staleTime: 30_000 });
}
