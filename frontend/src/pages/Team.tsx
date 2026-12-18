import { Plus } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { Badge, Button } from "@/components/ui";
import { api, type Member } from "@/lib/api";
import { formatDate, initials, roleLabel } from "@/lib/format";
import { useMe, useWorkspace } from "@/lib/session";

export function Team() {
  const { workspace } = useWorkspace();
  const { data: me } = useMe();
  const members = useQuery({
    queryKey: ["members", workspace?.id],
    queryFn: () => api<Member[]>(`/workspaces/${workspace!.id}/members`),
    enabled: !!workspace,
  });

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Team</h1>
          <p>Manage who can access the {workspace?.name} workspace.</p>
        </div>
        <Button disabled title="Inviting teammates arrives with roles and permissions">
          <Plus /> Invite member <small className="soon">Soon</small>
        </Button>
      </div>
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
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {members.data.map((m) => (
                <tr key={m.user_id}>
                  <td>
                    <span className="avatar">{initials(m.name)}</span>
                    <div>
                      <b>
                        {m.name}
                        {m.user_id === me?.user.id && " (you)"}
                      </b>
                      <small>{m.email}</small>
                    </div>
                  </td>
                  <td>
                    <Badge>{roleLabel[m.role]}</Badge>
                  </td>
                  <td>{formatDate(m.joined_at)}</td>
                  <td>
                    <Badge tone={m.status === "active" ? "success" : "warning"}>{m.status === "active" ? "Active" : "Invited"}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </article>
      <p className="pageNote">
        <b>Roles:</b> Admins manage the workspace, members and billing. Editors build and run workflows. Viewers can see
        workflows and runs but can't change anything.
      </p>
    </>
  );
}
