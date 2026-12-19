import type { Me } from "@/lib/api";
import { pendingInvite } from "@/lib/invite";

/** Where a signed-in user belongs right now. */
export function nextPathFor(me: Me): string {
  if (!me.user.email_verified) return "/verify";
  // Someone who came from an invitation goes back to it instead of creating a workspace of their own.
  const invite = pendingInvite();
  if (invite) return `/invite/${invite}`;
  if (me.workspaces.length === 0) return "/onboarding";
  return "/dashboard";
}
