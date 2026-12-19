export type Screen =
  | "landing"
  | "login"
  | "signup"
  | "verify"
  | "onboarding"
  | "dashboard"
  | "workflows"
  | "templates"
  | "builder"
  | "runs"
  | "run"
  | "connections"
  | "team"
  | "approvals"
  | "audit"
  | "billing"
  | "settings"
  | "design";

/** URL for each screen. Screens with an id (a run, a workflow) get real params in later phases. */
export const screenPaths: Record<Screen, string> = {
  landing: "/",
  login: "/login",
  signup: "/signup",
  verify: "/verify",
  onboarding: "/onboarding",
  dashboard: "/dashboard",
  workflows: "/workflows",
  templates: "/templates",
  builder: "/workflows?new=1",
  runs: "/runs",
  run: "/runs",
  connections: "/connections",
  team: "/team",
  approvals: "/approvals",
  audit: "/audit",
  billing: "/billing",
  settings: "/settings",
  design: "/design",
};

