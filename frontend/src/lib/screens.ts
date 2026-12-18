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
  builder: "/workflows/builder",
  runs: "/runs",
  run: "/runs/run_9F41Z",
  connections: "/connections",
  team: "/team",
  billing: "/billing",
  settings: "/settings",
  design: "/design",
};

/** Path the "Use template" flow opens: the template configured as a draft. */
export const templateDraftPath = "/templates/configure";
