/**
 * Live updates over server-sent events (the API's /events streams).
 *
 * - useLiveRun: the run page gets the whole run pushed the moment a step changes.
 * - useLiveWorkspace: mounted once in the app shell; tells the runs list, counts and dashboard to refresh
 *   when any run in the workspace changes.
 *
 * If a stream can't be kept open (login expired, network, a proxy that buffers), the queries fall back
 * to polling, so the page is never stale for long.
 */
import { useEffect, useRef, useSyncExternalStore } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { API_BASE, refreshSession, type RunDetail } from "@/lib/api";

const RETRY_MS = [1000, 3000, 10000, 30000];
const liveRunListeners = new Set<() => void>();

/** Opens an EventSource and keeps it open: refreshes the login on 401 and backs off between failures. */
function openStream(url: string, handlers: Record<string, (data: unknown) => void>, onState: (live: boolean) => void) {
  let es: EventSource | null = null;
  let failures = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;

  const connect = () => {
    if (stopped) return;
    es = new EventSource(url, { withCredentials: true });
    es.onopen = () => {
      failures = 0;
      onState(true);
    };
    for (const [name, fn] of Object.entries(handlers)) {
      es.addEventListener(name, (e) => fn(JSON.parse((e as MessageEvent).data)));
    }
    es.onerror = () => {
      if (!es || es.readyState !== EventSource.CLOSED) return; // the browser is already reconnecting
      onState(false);
      es = null;
      const wait = RETRY_MS[Math.min(failures, RETRY_MS.length - 1)];
      failures += 1;
      // The usual cause of a closed stream is an expired login cookie: refresh it, then reconnect.
      void refreshSession().finally(() => {
        timer = setTimeout(connect, wait);
      });
    };
  };
  connect();
  return {
    close() {
      stopped = true;
      clearTimeout(timer);
      es?.close();
      onState(false);
    },
  };
}

// ---- Workspace stream state, shared with the queries that decide whether to poll ----

let workspaceLive = false;
const listeners = new Set<() => void>();
function setWorkspaceLive(v: boolean) {
  if (v === workspaceLive) return;
  workspaceLive = v;
  listeners.forEach((l) => l());
}
export function useWorkspaceLive(): boolean {
  return useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => workspaceLive,
    () => false,
  );
}

export function useLiveWorkspace(base: string) {
  const qc = useQueryClient();
  useEffect(() => {
    if (!base || typeof EventSource === "undefined") return;
    let pending: ReturnType<typeof setTimeout> | undefined;
    const refresh = () => {
      // Many runs can change at once; refresh at most every 750 ms.
      if (pending) return;
      pending = setTimeout(() => {
        pending = undefined;
        for (const key of ["runs", "run-counts", "stats", "workflows", "workflow", "approvals", "usage", "getting-started"]) {
          void qc.invalidateQueries({ queryKey: [key, base] });
        }
        void qc.invalidateQueries({ queryKey: ["notifications"] });
      }, 750);
    };
    const stream = openStream(`${API_BASE}${base}/events`, { runs: refresh, ready: () => {} }, setWorkspaceLive);
    return () => {
      clearTimeout(pending);
      stream.close();
    };
  }, [base, qc]);
}

/** Push updates for one run into the ["run", base, runId] query. Returns whether the stream is open. */
export function useLiveRun(base: string, runId: string | undefined, finished: boolean): boolean {
  const qc = useQueryClient();
  const live = useRef(false);
  const state = useSyncExternalStore(
    (l) => ((liveRunListeners.add(l), () => liveRunListeners.delete(l))),
    () => live.current,
    () => false,
  );
  useEffect(() => {
    if (!base || !runId || finished || typeof EventSource === "undefined") return;
    const set = (v: boolean) => {
      live.current = v;
      liveRunListeners.forEach((l) => l());
    };
    let stream: { close(): void } | null = null;
    stream = openStream(
      `${API_BASE}${base}/runs/${runId}/events`,
      {
        run: (data) => qc.setQueryData(["run", base, runId], data as RunDetail),
        end: () => stream?.close(),
      },
      set,
    );
    return () => stream?.close();
  }, [base, runId, finished, qc]);
  return state;
}
