import { useState } from "react";
import {
  ArrowRight,
  BarChart3,
  CalendarClock,
  Check,
  GraduationCap,
  Headphones,
  IndianRupee,
  Plus,
  ReceiptIndianRupee,
  UserCheck,
  Users,
  Webhook,
} from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { Badge, BrandLogo, Button, IconTile, Logo, type BrandName } from "@/components/ui";
import { FieldError, FormError } from "@/components/forms";
import { ApiError, api, type Workspace } from "@/lib/api";
import { useMe, useWorkspace } from "@/lib/session";

// Matches the Goal values in backend/app/schemas/account.py.
export const GOALS: Array<{ id: string; label: string; hint: string; icon: React.ReactNode }> = [
  { id: "payments_invoices", label: "Payments & invoices", hint: "Receipts, GST invoices, overdue reminders", icon: <IndianRupee /> },
  { id: "enquiries_leads", label: "Enquiries & leads", hint: "Route enquiries, follow up automatically", icon: <Users /> },
  { id: "reminders_followups", label: "Reminders & appointments", hint: "Confirmations, reminders, no-show follow-ups", icon: <CalendarClock /> },
  { id: "orders_shipping", label: "Orders & shipping", hint: "Order updates, low stock alerts, returns", icon: <ReceiptIndianRupee /> },
  { id: "support_tickets", label: "Support tickets", hint: "Triage, SLA alerts, draft replies", icon: <Headphones /> },
  { id: "hr_approvals", label: "HR & approvals", hint: "Onboarding, leave and purchase approvals", icon: <UserCheck /> },
  { id: "events_clubs", label: "Events & clubs", hint: "Registrations, reminders, certificates", icon: <GraduationCap /> },
  { id: "reports_summaries", label: "Reports & summaries", hint: "Daily sales, weekly reports, digests", icon: <BarChart3 /> },
  { id: "developer_webhooks", label: "Developer webhooks", hint: "Relay, transform, sync, monitor uptime", icon: <Webhook /> },
];

const TEAM_SIZES = [
  { id: "just_me", label: "Just me" },
  { id: "2_10", label: "2–10" },
  { id: "11_50", label: "11–50" },
  { id: "50_plus", label: "50+" },
];

const APPS: BrandName[] = ["Google Sheets", "Gmail", "WhatsApp", "Razorpay", "Slack", "Zoho", "Tally", "Shopify"];

const toggle = (list: string[], item: string) => (list.includes(item) ? list.filter((x) => x !== item) : [...list, item]);

export function Onboarding() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data: me } = useMe();
  const { switchTo } = useWorkspace();
  const isAdditional = (me?.workspaces.length ?? 0) > 0;

  const [step, setStep] = useState(1);
  const [name, setName] = useState("");
  const [teamSize, setTeamSize] = useState("just_me");
  const [goals, setGoals] = useState<string[]>([]);
  const [apps, setApps] = useState<string[]>([]);

  const create = useMutation({
    mutationFn: () =>
      api<Workspace>("/workspaces", { method: "POST", body: { name, team_size: teamSize, goals, apps } }),
    onSuccess: async (ws) => {
      await qc.invalidateQueries({ queryKey: ["me"] });
      switchTo(ws.id);
      navigate("/dashboard", { replace: true });
    },
    onError: (err) => {
      if (err instanceof ApiError && err.fieldErrors.name) setStep(1);
    },
  });
  const fields = create.error instanceof ApiError ? create.error.fieldErrors : {};

  const next = () => (step < 3 ? setStep(step + 1) : create.mutate());

  return (
    <div className="onboarding">
      <header>
        <Logo />
        <span>
          Step {step} of 3{isAdditional && <> · <Link to="/dashboard">Cancel</Link></>}
        </span>
      </header>
      <div className="progress">
        <i style={{ width: `${(step / 3) * 100}%` }} />
      </div>
      <form
        className="onboardCard"
        onSubmit={(e) => {
          e.preventDefault();
          next();
        }}
      >
        {step === 1 && (
          <>
            <Badge>{isAdditional ? "NEW WORKSPACE" : "WELCOME TO FLOWPILOT"}</Badge>
            <h2>Create your workspace</h2>
            <p>This is where your team builds and watches its workflows. Agencies often keep one per client.</p>
            <label htmlFor="ws-name">Workspace name</label>
            <input id="ws-name" placeholder="e.g. Madras Threads" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} autoFocus />
            <FieldError message={fields.name} />
            <label htmlFor="team-size">Team size</label>
            <select id="team-size" value={teamSize} onChange={(e) => setTeamSize(e.target.value)}>
              {TEAM_SIZES.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
          </>
        )}
        {step === 2 && (
          <>
            <Badge>YOUR GOALS</Badge>
            <h2>What do you want to automate?</h2>
            <p>Pick any that apply. We'll suggest templates that fit. You can change this later.</p>
            <div className="choiceGrid">
              {GOALS.map((g) => {
                const on = goals.includes(g.id);
                return (
                  <button type="button" key={g.id} className={on ? "selected" : ""} aria-pressed={on} onClick={() => setGoals(toggle(goals, g.id))}>
                    <IconTile>{g.icon}</IconTile>
                    <span className="choiceText">
                      <b>{g.label}</b>
                      <small>{g.hint}</small>
                    </span>
                    {on ? <Check /> : <Plus />}
                  </button>
                );
              })}
            </div>
          </>
        )}
        {step === 3 && (
          <>
            <Badge>YOUR APPS</Badge>
            <h2>Which apps does your team use?</h2>
            <p>This shapes the templates we show first. You'll connect each app securely when a workflow needs it.</p>
            <div className="choiceGrid">
              {APPS.map((a) => {
                const on = apps.includes(a);
                return (
                  <button type="button" key={a} className={on ? "selected" : ""} aria-pressed={on} onClick={() => setApps(toggle(apps, a))}>
                    <BrandLogo name={a} labelled />
                    {a}
                    {on ? <Check /> : <Plus />}
                  </button>
                );
              })}
            </div>
          </>
        )}
        <FormError error={Object.keys(fields).length ? null : create.error} />
        <div className="formActions">
          {step > 1 && (
            <Button type="button" variant="ghost" onClick={() => setStep(step - 1)}>
              Back
            </Button>
          )}
          <Button type="submit" disabled={create.isPending || (step === 1 && !name.trim())}>
            {step === 3 ? (create.isPending ? "Creating workspace…" : "Finish setup") : "Continue"} <ArrowRight />
          </Button>
        </div>
      </form>
    </div>
  );
}
