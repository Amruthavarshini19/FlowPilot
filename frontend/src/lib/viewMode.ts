import { useSyncExternalStore } from "react";

/** Simple view hides technical detail (advanced settings, raw JSON, step ids); Advanced shows everything. */
export type ViewMode = "simple" | "advanced";
const KEY = "fp_view_mode";
const listeners = new Set<() => void>();

function read(): ViewMode {
  try {
    return localStorage.getItem(KEY) === "advanced" ? "advanced" : "simple";
  } catch {
    return "simple";
  }
}

export function setViewMode(m: ViewMode) {
  try {
    localStorage.setItem(KEY, m);
  } catch {
    /* private browsing: still switch for this page */
  }
  current = m;
  listeners.forEach((l) => l());
}

let current: ViewMode = typeof window === "undefined" ? "simple" : read();

export function useViewMode(): ViewMode {
  return useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => current,
    () => "simple",
  );
}
