import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ApiError, api, type Me, type WorkspaceSummary } from "@/lib/api";

const WORKSPACE_KEY = "flowpilot.workspace";

/** The signed-in user. `data` is null when nobody is logged in. */
export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api<Me>("/me");
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null;
        throw err;
      }
    },
    staleTime: 60_000,
  });
}

export function useSetMe() {
  const qc = useQueryClient();
  return useCallback((me: Me | null) => qc.setQueryData(["me"], me), [qc]);
}

export function useLogout() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST" }),
    onSettled: () => {
      qc.clear();
      qc.setQueryData(["me"], null);
      navigate("/login");
    },
  });
}

// ---- Current workspace ---------------------------------------------------------

type WorkspaceCtx = {
  workspace: WorkspaceSummary | null;
  workspaces: WorkspaceSummary[];
  switchTo: (id: string) => void;
};

const Ctx = createContext<WorkspaceCtx>({ workspace: null, workspaces: [], switchTo: () => {} });

function readStoredId(): string | null {
  try {
    return localStorage.getItem(WORKSPACE_KEY);
  } catch {
    return null;
  }
}

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const { data: me } = useMe();
  const [selected, setSelected] = useState<string | null>(readStoredId);
  const workspaces = useMemo(() => me?.workspaces ?? [], [me]);
  const workspace = workspaces.find((w) => w.id === selected) ?? workspaces[0] ?? null;

  useEffect(() => {
    if (!workspace) return;
    try {
      localStorage.setItem(WORKSPACE_KEY, workspace.id);
    } catch {
      /* storage unavailable: selection lasts for this tab only */
    }
  }, [workspace]);

  const value = useMemo(() => ({ workspace, workspaces, switchTo: setSelected }), [workspace, workspaces]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useWorkspace = () => useContext(Ctx);
