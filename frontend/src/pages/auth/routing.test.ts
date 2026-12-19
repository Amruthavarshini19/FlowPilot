import { afterEach, describe, expect, it } from "vitest";
import type { Me } from "@/lib/api";
import { forgetInvite, rememberInvite } from "@/lib/invite";
import { nextPathFor } from "./routing";

const me = (verified: boolean, workspaces = 0): Me => ({
  user: { id: "u", email: "ravi@example.com", name: "Ravi", email_verified: verified, timezone: "Asia/Kolkata", auth_provider: "password", created_at: "" },
  workspaces: Array.from({ length: workspaces }, (_, i) => ({ id: `w${i}`, name: "W", plan: "starter", role: "viewer" })),
});

describe("nextPathFor", () => {
  afterEach(forgetInvite);
  it("sends new people to onboarding and members to the dashboard", () => {
    expect(nextPathFor(me(false))).toBe("/verify");
    expect(nextPathFor(me(true))).toBe("/onboarding");
    expect(nextPathFor(me(true, 1))).toBe("/dashboard");
  });
  it("brings invited people back to their invitation instead of onboarding", () => {
    rememberInvite("tok123");
    expect(nextPathFor(me(false))).toBe("/verify"); // verify first
    expect(nextPathFor(me(true))).toBe("/invite/tok123");
    expect(nextPathFor(me(true, 2))).toBe("/invite/tok123");
  });
});
