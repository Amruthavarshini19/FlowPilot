import type { Me } from "@/lib/api";

/** Where a signed-in user belongs right now. */
export function nextPathFor(me: Me): string {
  if (!me.user.email_verified) return "/verify";
  if (me.workspaces.length === 0) return "/onboarding";
  return "/dashboard";
}
