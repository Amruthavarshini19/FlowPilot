import { useEffect } from "react";
import { ArrowRight, LogOut, Users } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button, IconTile } from "@/components/ui";
import { FormError } from "@/components/forms";
import { ApiError, api, type InvitePreview, type Me } from "@/lib/api";
import { roleLabel } from "@/lib/format";
import { forgetInvite, rememberInvite } from "@/lib/invite";
import { useMe, useWorkspace } from "@/lib/session";
import { AuthLayout } from "./auth/AuthLayout";

const ROLE_CAN = {
  admin: "manage the workspace, its members and connections, and build and run workflows",
  editor: "build, test and run workflows",
  viewer: "see workflows and runs, and approve requests sent to you",
} as const;

/** /invite/:token — the link in an invitation email. Works whether or not you have an account yet. */
export function InviteAccept() {
  const { token = "" } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useMe();
  // Log out but stay on this page, so the invited person can sign up or log in right here.
  const logout = useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST" }),
    onSettled: () => qc.setQueryData(["me"], null),
  });
  const { switchTo } = useWorkspace();
  const invite = useQuery({ queryKey: ["invite", token], queryFn: () => api<InvitePreview>(`/invitations/${token}`), retry: false });

  useEffect(() => rememberInvite(token), [token]);

  const accept = useMutation({
    mutationFn: () => api<{ workspace_id: string; me: Me }>(`/invitations/${token}/accept`, { method: "POST" }),
    onSuccess: ({ workspace_id, me: fresh }) => {
      forgetInvite();
      qc.setQueryData(["me"], fresh);
      switchTo(workspace_id);
      navigate("/dashboard", { replace: true });
    },
  });

  const inv = invite.data;
  const user = me.data?.user;
  const signedInAsSomeoneElse = !!user && !!inv && user.email.toLowerCase() !== inv.email;
  const closed = inv && inv.status !== "pending";

  return (
    <AuthLayout title={<>Join your team on <em>FlowPilot.</em></>} subtitle="Workflows your whole team can see, trust and fix.">
      <div className="formCard inviteCard">
        <IconTile>
          <Users />
        </IconTile>
        {invite.isLoading && <p>Checking your invitation…</p>}
        {invite.isError && (
          <>
            <h2>This link doesn't work</h2>
            <p>{invite.error instanceof ApiError ? invite.error.message : "Something went wrong."} Ask the person who invited you to send a new one.</p>
            <Link to="/">Go to FlowPilot</Link>
          </>
        )}
        {inv && (
          <>
            <h2>Join {inv.workspace_name}</h2>
            <p>
              {inv.invited_by ?? "An admin"} invited <b>{inv.email}</b> as <b>{roleLabel[inv.role].toLowerCase()}</b>. You'll be able to {ROLE_CAN[inv.role]}.
            </p>
            {closed && (
              <p className="formError" role="alert">
                {inv.status === "expired" ? "This invitation has expired. Ask for a new one." : inv.status === "accepted" ? "This invitation has already been used." : "This invitation was cancelled."}
              </p>
            )}
            {!closed && me.isSuccess && !user && (
              <div className="stack">
                {inv.has_account ? (
                  <Button className="full" onClick={() => navigate(`/login?email=${encodeURIComponent(inv.email)}`)}>
                    Log in as {inv.email} <ArrowRight />
                  </Button>
                ) : (
                  <Button className="full" onClick={() => navigate(`/signup?email=${encodeURIComponent(inv.email)}`)}>
                    Create your account <ArrowRight />
                  </Button>
                )}
                <small>You'll come back here to join once you're in.</small>
              </div>
            )}
            {!closed && user && !user.email_verified && (
              <Button className="full" onClick={() => navigate("/verify")}>
                Verify your email first <ArrowRight />
              </Button>
            )}
            {!closed && signedInAsSomeoneElse && (
              <div className="stack">
                <p className="hint warn">
                  You're logged in as {user!.email}, but this invitation is for {inv.email}.
                </p>
                <Button variant="secondary" className="full" onClick={() => logout.mutate()}>
                  <LogOut /> Log out, then continue as {inv.email}
                </Button>
              </div>
            )}
            {!closed && user?.email_verified && !signedInAsSomeoneElse && (
              <Button className="full" onClick={() => accept.mutate()} disabled={accept.isPending}>
                {accept.isPending ? "Joining…" : `Join ${inv.workspace_name}`} <ArrowRight />
              </Button>
            )}
            <FormError error={accept.error} />
            {(closed || invite.isError) && (
              <button type="button" className="linkButton" onClick={() => { forgetInvite(); navigate("/"); }}>
                Continue without joining
              </button>
            )} {/* prettier-ignore */}
          </>
        )}
      </div>
    </AuthLayout>
  );
}
