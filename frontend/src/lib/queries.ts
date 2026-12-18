import { useQuery } from "@tanstack/react-query";
import {
  api,
  TERMINAL,
  type ConnectionList,
  type NodeTypeInfo,
  type RunDetail,
  type RunPage,
  type Stats,
  type Template,
  type WorkflowDetail,
  type WorkflowSummary,
} from "@/lib/api";
import { useWorkspace } from "@/lib/session";

/** Base path for the current workspace's API. */
export function useWs() {
  const { workspace } = useWorkspace();
  return { ws: workspace, base: workspace ? `/workspaces/${workspace.id}` : "", canEdit: workspace?.role !== "viewer" };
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
  const params = new URLSearchParams({ limit: String(limit) });
  Object.entries(filters).forEach(([k, v]) => v !== undefined && v !== "" && params.set(k, String(v)));
  return useQuery({
    queryKey: ["runs", base, params.toString()],
    queryFn: () => api<RunPage>(`${base}/runs?${params}`),
    enabled: !!base,
    refetchInterval: 4000, // runs change in the background; keep the list current
  });
}

export function useRun(runId: string | undefined) {
  const { base } = useWs();
  return useQuery({
    queryKey: ["run", base, runId],
    queryFn: () => api<RunDetail>(`${base}/runs/${runId}`),
    enabled: !!base && !!runId,
    // Refresh while the run is still moving; stop once it has finished.
    refetchInterval: (q) => (q.state.data && TERMINAL.includes(q.state.data.status) ? false : 1500),
  });
}

export function useRunCounts() {
  const { base } = useWs();
  return useQuery({
    queryKey: ["run-counts", base],
    queryFn: () => api<{ needs_attention: number; failed: number }>(`${base}/runs/counts`),
    enabled: !!base,
    refetchInterval: 15000,
  });
}

export function useStats(days: 7 | 30) {
  const { base } = useWs();
  return useQuery({ queryKey: ["stats", base, days], queryFn: () => api<Stats>(`${base}/stats?days=${days}`), enabled: !!base, refetchInterval: 15000 });
}

export function useConnections() {
  const { base } = useWs();
  return useQuery({ queryKey: ["connections", base], queryFn: () => api<ConnectionList>(`${base}/connections`), enabled: !!base });
}
