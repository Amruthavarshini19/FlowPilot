import { useState } from "react";
import { Download } from "lucide-react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { API_BASE, api, type AuditItem, type AuditPage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useWs } from "@/lib/queries";

const AREAS = [
  ["", "Everything"],
  ["workflow", "Workflows"],
  ["run", "Runs"],
  ["approval", "Approvals"],
  ["member", "Team"],
  ["connection", "Connections"],
  ["secret", "Secrets"],
  ["workspace", "Workspace settings"],
] as const;

const VERB: Record<string, string> = {
  "workflow.created": "created workflow",
  "workflow.edited": "edited workflow",
  "workflow.published": "published workflow",
  "workflow.paused": "paused workflow",
  "workflow.resumed": "switched on workflow",
  "workflow.deleted": "deleted workflow",
  "run.replayed": "replayed run",
  "run.cancelled": "cancelled run",
  "approval.approved": "approved",
  "approval.rejected": "rejected",
  "member.invited": "invited",
  "member.invite_resent": "resent the invitation to",
  "member.invite_revoked": "cancelled the invitation to",
  "member.joined": "joined the workspace",
  "member.role_changed": "changed a member's role",
  "member.removed": "removed a member",
  "member.left": "left the workspace",
  "connection.added": "connected",
  "connection.removed": "disconnected",
  "secret.created": "added secret",
  "secret.replaced": "replaced secret",
  "secret.removed": "removed secret",
  "workspace.created": "created the workspace",
  "workspace.updated": "changed workspace settings",
  "workspace.alerts_changed": "changed where alerts go",
};

/** The interesting bit of the summary, in words (falls back to the raw details). */
function what(a: AuditItem): string {
  const s = a.summary as Record<string, unknown>;
  const v = (k: string) => (s[k] == null ? "" : String(s[k]));
  if (a.action.startsWith("member.invite") || a.action === "member.invited") return `${v("email")}${s.role ? ` as ${v("role")}` : ""}`;
  if (a.action === "member.role_changed") return `${v("from")} → ${v("to")}`;
  if (a.action.startsWith("approval.")) return `“${v("title")}”${s.comment ? `: “${v("comment")}”` : ""} (${v("via")})`;
  if (a.action.startsWith("secret.")) return v("name") || v("account");
  if (a.action.startsWith("connection.")) return v("account");
  if (s.name || s.version) return [s.name ? `“${v("name")}”` : "", s.version ? `v${v("version")}` : ""].filter(Boolean).join(" ");
  const rest = Object.entries(s).filter(([, x]) => x !== "" && x != null);
  return rest.length ? rest.map(([k, x]) => `${k}: ${typeof x === "object" ? JSON.stringify(x) : String(x)}`).join(", ") : "";
}

export function AuditLog() {
  const { base, isAdmin } = useWs();
  const [area, setArea] = useState("");
  const [actor, setActor] = useState("");
  const query = (before?: string | null) =>
    new URLSearchParams({ limit: "50", ...(area ? { action: area } : {}), ...(actor ? { actor } : {}), ...(before ? { before } : {}) }).toString();
  const q = useInfiniteQuery({
    queryKey: ["audit", base, area, actor],
    queryFn: ({ pageParam }) => api<AuditPage>(`${base}/audit?${query(pageParam)}`),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_before,
    enabled: !!base && isAdmin,
  });
  const rows = q.data?.pages.flatMap((p) => p.items) ?? [];
  if (!isAdmin) return <p className="emptyNote">Only workspace admins can see the audit log.</p>;
  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Audit log</h1>
          <p>Who changed what, and when. Entries can't be edited or deleted.</p>
        </div>
        <a className="button secondary" href={`${API_BASE}${base}/audit.csv?${new URLSearchParams({ ...(area ? { action: area } : {}), ...(actor ? { actor } : {}) })}`}>
          <Download /> Export CSV
        </a>
      </div>
      <div className="filters">
        <select aria-label="Area" value={area} onChange={(e) => setArea(e.target.value)}>
          {AREAS.map(([v, l]) => (
            <option key={v} value={v}>{l}</option>
          ))}
        </select>
        <input aria-label="Person's email" placeholder="Filter by person's email" value={actor} onChange={(e) => setActor(e.target.value.trim())} />
      </div>
      <article className="panel recent">
        {q.isLoading && <p className="emptyNote">Loading…</p>}
        {q.isSuccess && rows.length === 0 && <p className="emptyNote">Nothing recorded yet for this filter.</p>}
        {rows.length > 0 && (
          <table className="auditTable">
            <thead>
              <tr>
                <th>When (IST)</th>
                <th>Who</th>
                <th>What</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id}>
                  <td>{formatDateTime(a.created_at)}</td>
                  <td>
                    <b>{a.actor?.name ?? (a.action.startsWith("approval.") ? String(a.summary.by ?? "Approver") : "FlowPilot")}</b>
                    <small>{a.actor?.email ?? ""}</small>
                  </td>
                  <td>{VERB[a.action] ?? a.action}</td>
                  <td className="auditWhat">{what(a)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {q.hasNextPage && (
          <Button variant="secondary" onClick={() => q.fetchNextPage()} disabled={q.isFetchingNextPage}>
            {q.isFetchingNextPage ? "Loading…" : "Show older"}
          </Button>
        )}
      </article>
    </>
  );
}
