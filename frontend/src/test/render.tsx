import { render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import App from "@/App";
import type { Me } from "@/lib/api";
import { WorkspaceProvider } from "@/lib/session";
import { ThemeProvider } from "@/lib/theme";

export const ws = { id: "ws1", name: "Madras Threads", plan: "starter" as const, role: "admin" as const };

export function meWith(overrides: { verified?: boolean; workspaces?: Me["workspaces"] } = {}): Me {
  return {
    user: {
      id: "u1",
      email: "priya@madrasthreads.in",
      name: "Priya Raman",
      email_verified: overrides.verified ?? true,
      timezone: "Asia/Kolkata",
      auth_provider: "password",
      created_at: "2026-12-18T10:00:00Z",
    },
    workspaces: overrides.workspaces ?? [ws],
  };
}

/** Fake the API: `me` null means logged out. Other paths answer from `routes`. */
export function mockApi(me: Me | null, routes: Record<string, unknown> = {}) {
  const json = (status: number, body: unknown) =>
    Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
  return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = String(input).replace(/^.*\/api\/v1/, "");
    if (url === "/me") return me ? json(200, me) : json(401, { error: { code: "not_authenticated", message: "Please log in." } });
    if (url === "/auth/refresh") return json(401, { error: { code: "not_authenticated", message: "" } });
    if (url in routes) return json(200, routes[url]);
    return json(404, { error: { code: "not_found", message: "Not found" } });
  });
}

export function renderApp(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <ThemeProvider>
          <WorkspaceProvider>
            <App />
          </WorkspaceProvider>
        </ThemeProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
