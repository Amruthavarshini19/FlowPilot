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
      (this.details as Array<{ field: string; message: string }>).map((d) => [d.field, d.message.replace(/^Value error, /, "")]),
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

function refreshSession(): Promise<boolean> {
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
    throw new ApiError(res.status, err.code ?? "http_error", err.message ?? res.statusText, err.details);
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

export type Health = { status: "ok" | "degraded"; version: string; checks: Record<string, "ok" | "error"> };
