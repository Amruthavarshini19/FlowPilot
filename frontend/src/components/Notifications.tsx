import { useState } from "react";
import { AlertTriangle, Bell, CheckCheck, ClipboardCheck, Gauge, Mail, ShieldCheck } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui";
import { ago } from "@/components/run";
import { api } from "@/lib/api";
import { useWorkspaceLive } from "@/lib/live";
import { useDismiss } from "@/lib/useDismiss";

export type NotificationItem = {
  id: string;
  kind: string;
  title: string;
  body: string | null;
  link: string | null;
  count: number;
  read: boolean;
  created_at: string;
  workspace_name: string | null;
};

const ICON: Record<string, React.ReactNode> = {
  run_failed: <AlertTriangle />,
  approval_requested: <ClipboardCheck />,
  approval_decided: <ShieldCheck />,
  usage: <Gauge />,
  invitation: <Mail />,
};

export function useNotifications() {
  const live = useWorkspaceLive();
  return useQuery({
    queryKey: ["notifications"],
    queryFn: () => api<{ unread: number; items: NotificationItem[] }>("/notifications"),
    refetchInterval: live ? 60_000 : 20_000, // live updates refresh it sooner (see lib/live)
  });
}

/** The bell: failed runs, approvals waiting for you, usage warnings, invitations. */
export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  const n = useNotifications();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const read = useMutation({
    mutationFn: (id?: string) => api<void>(id ? `/notifications/${id}/read` : "/notifications/read-all", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const unread = n.data?.unread ?? 0;
  return (
    <div className="menuAnchor bellAnchor" ref={ref}>
      <Button variant="ghost" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Bell />
        {unread > 0 && <b className="bellCount">{unread > 9 ? "9+" : unread}</b>}
      </Button>
      {open && (
        <div className="menu right bellMenu" role="menu">
          <div className="bellHead">
            <b>Notifications</b>
            {unread > 0 && (
              <button className="linkButton" onClick={() => read.mutate(undefined)}>
                <CheckCheck /> Mark all read
              </button>
            )}
          </div>
          {n.data?.items.length === 0 && <p className="emptyNote">Nothing yet. Failed runs, approvals waiting for you and usage warnings show up here.</p>}
          {n.data?.items.map((it) => (
            <button
              key={it.id}
              role="menuitem"
              className={`bellItem ${it.read ? "" : "isUnread"}`}
              onClick={() => {
                if (!it.read) read.mutate(it.id);
                setOpen(false);
                if (it.link) navigate(it.link);
              }}
            >
              <span className={`bellIcon k-${it.kind}`}>{ICON[it.kind] ?? <Bell />}</span>
              <span>
                <b>
                  {it.title}
                  {it.count > 1 && <em> ×{it.count}</em>}
                </b>
                {it.body && <small>{it.body}</small>}
                <small className="when">
                  {ago(it.created_at)}
                  {it.workspace_name ? ` · ${it.workspace_name}` : ""}
                </small>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
