import { useState } from "react";
import { LogOut, Mail, RefreshCcw, Trash2, UserPlus, X } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Badge, Button } from "@/components/ui";
import { FormError } from "@/components/forms";
import { ago } from "@/components/run";
import { api, type Invitation, type Member, type Role } from "@/lib/api";
import { formatDate, initials, roleLabel } from "@/lib/format";
import { useInvitations, useWs } from "@/lib/queries";
import { useMe, useWorkspace } from "@/lib/session";

const ROLES: Role[] = ["admin", "editor", "viewer"];

function InviteForm() {
  const { base } = useWs();
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("editor");
  const [sent, setSent] = useState<string | null>(null);
  const invite = useMutation({
    mutationFn: () => api<Invitation>(`${base}/invitations`, { method: "POST", body: { email, role } }),
    onSuccess: (inv) => {
      setSent(inv.email);
      setEmail("");
      void qc.invalidateQueries({ queryKey: ["invitations", base] });
    },
  });
  return (
    <form className="panel inviteForm" onSubmit={(e) => { e.preventDefault(); setSent(null); invite.mutate(); }}>
      <h3><UserPlus /> Invite someone</h3>
      <div className="inviteRow">
        <input type="email" required placeholder="name@company.in" aria-label="Email address" value={email} onChange={(e) => setEmail(e.target.value)} />
        <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          {ROLES.map((r) => <option key={r} value={r}>{roleLabel[r]}</option>)}
        </select>
        <Button type="submit" disabled={invite.isPending}>
          <Mail /> {invite.isPending ? "Sending…" : "Send invite"}
        </Button>
      </div>
      {sent && <p className="noticeOk" role="status">Invitation emailed to {sent}. The link works for 7 days.</p>}
      <FormError error={invite.error} />
    </form>
  ); // prettier-ignore
}

export function Team() {
  const { workspace } = useWorkspace();
  const { base, isAdmin } = useWs();
  const { data: me } = useMe();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const members = useQuery({ queryKey: ["members", base], queryFn: () => api<Member[]>(`${base}/members`), enabled: !!base });
  const invites = useInvitations(isAdmin);
  const admins = members.data?.filter((m) => m.role === "admin").length ?? 0;

  const changeRole = useMutation({
    mutationFn: ({ id, role }: { id: string; role: Role }) => api<Member[]>(`${base}/members/${id}`, { method: "PATCH", body: { role } }),
    onSuccess: (data) => qc.setQueryData(["members", base], data),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api<void>(`${base}/members/${id}`, { method: "DELETE" }),
    onSuccess: (_d, id) => {
      if (id === me?.user.id) {
        void qc.invalidateQueries({ queryKey: ["me"] });
        navigate("/dashboard");
      } else void qc.invalidateQueries({ queryKey: ["members", base] });
    },
  });
  const resend = useMutation({
    mutationFn: (id: string) => api<Invitation>(`${base}/invitations/${id}/resend`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["invitations", base] }),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api<void>(`${base}/invitations/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["invitations", base] }),
  });

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Team</h1>
          <p>Who can use the {workspace?.name} workspace, and what each person can do.</p>
        </div>
      </div>
      {isAdmin && <InviteForm />}
      <FormError error={changeRole.error ?? remove.error ?? resend.error ?? revoke.error} />
      <article className="panel recent">
        {members.isLoading && <p className="emptyNote">Loading members…</p>}
        {members.isError && <p className="formError">Couldn't load members. Refresh to try again.</p>}
        {members.data && (
          <table>
            <thead>
              <tr>
                <th>Member</th>
                <th>Role</th>
                <th>Joined</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {members.data.map((m) => {
                const self = m.user_id === me?.user.id;
                const lastAdmin = m.role === "admin" && admins <= 1;
                return (
                  <tr key={m.user_id}>
                    <td>
                      <span className="avatar">{initials(m.name)}</span>
                      <div>
                        <b>{m.name}{self && " (you)"}</b>
                        <small>{m.email}</small>
                      </div>
                    </td>
                    <td>
                      {isAdmin && !lastAdmin ? (
                        <select aria-label={`Role for ${m.name}`} value={m.role} disabled={changeRole.isPending}
                          onChange={(e) => {
                            const role = e.target.value as Role;
                            if (!self || window.confirm(`Change your own role to ${roleLabel[role]}? You may lose access to this page.`)) changeRole.mutate({ id: m.user_id, role });
                          }}>
                          {ROLES.map((r) => <option key={r} value={r}>{roleLabel[r]}</option>)}
                        </select>
                      ) : (
                        <Badge>{roleLabel[m.role]}</Badge>
                      )}
                    </td>
                    <td>{formatDate(m.joined_at)}</td>
                    <td className="rowActions">
                      {self && !lastAdmin && (
                        <Button variant="ghost" onClick={() => window.confirm(`Leave ${workspace?.name}? You'll need a new invitation to come back.`) && remove.mutate(m.user_id)}>
                          <LogOut /> Leave
                        </Button>
                      )}
                      {!self && isAdmin && !lastAdmin && (
                        <Button variant="ghost" aria-label={`Remove ${m.name}`}
                          onClick={() => window.confirm(`Remove ${m.name} from ${workspace?.name}? Their access ends straight away.`) && remove.mutate(m.user_id)}>
                          <Trash2 />
                        </Button>
                      )}
                    </td>
                  </tr>
                ); // prettier-ignore
              })}
            </tbody>
          </table>
        )}
      </article>

      {isAdmin && (invites.data?.length ?? 0) > 0 && (
        <>
          <h2 className="sectionLabel">Invitations</h2>
          <article className="panel recent">
            <table>
              <tbody>
                {invites.data!.map((i) => (
                  <tr key={i.id}>
                    <td>
                      <span className="avatar">{initials(i.email)}</span>
                      <div>
                        <b>{i.email}</b>
                        <small>Sent {ago(i.last_sent_at)}</small>
                      </div>
                    </td>
                    <td><Badge>{roleLabel[i.role]}</Badge></td>
                    <td><Badge tone={i.status === "pending" ? "warning" : "neutral"}>{i.status === "pending" ? "Invited" : "Expired"}</Badge></td>
                    <td className="rowActions">
                      <Button variant="ghost" onClick={() => resend.mutate(i.id)} disabled={resend.isPending}><RefreshCcw /> Resend</Button>
                      <Button variant="ghost" aria-label={`Cancel invitation for ${i.email}`} onClick={() => revoke.mutate(i.id)}><X /></Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </article>
        </>
      )} {/* prettier-ignore */}

      <p className="pageNote">
        <b>Roles:</b> Admins manage the workspace, members, connections, secrets and alerts. Editors build, test and run workflows. Viewers can see workflows and runs and
        approve requests sent to them, but can't change anything.
      </p>
    </>
  );
}
