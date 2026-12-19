import { useState } from "react";
import { AlertTriangle, Check, Gauge, Info } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button } from "@/components/ui";
import { FormError } from "@/components/forms";
import { api, type Meter, type PlanInfo, type Usage } from "@/lib/api";
import { formatDate, formatINRFromPaise } from "@/lib/format";
import { useUsage, useWs } from "@/lib/queries";

const METERS: Array<[keyof Usage["meters"], string, string]> = [
  ["runs", "Runs this month", "Live runs started by webhooks, schedules, Run now and replays. Test runs are free."],
  ["active_workflows", "Active workflows", "Published and switched on. Paused and draft workflows don't count."],
  ["seats", "Team seats", "Members plus pending invitations."],
  ["ai_calls", "FlowPilot AI calls", "Each AI step, generated workflow or failure explanation is one call."],
];

const n = (v: number) => v.toLocaleString("en-IN");

function MeterRow({ label, help, m }: { label: string; help: string; m: Meter }) {
  const pct = m.limit ? Math.min(100, (m.used / m.limit) * 100) : 0;
  return (
    <div className={`meterRow ${m.state}`}>
      <div>
        <b>{label}</b>
        <span>
          {n(m.used)} / {m.limit === null ? "Unlimited" : n(m.limit)}
          {m.state === "warning" && <Badge tone="warning">Over 80%</Badge>}
          {m.state === "full" && <Badge tone="error">Limit reached</Badge>}
        </span>
      </div>
      <div className="meterBar" role="progressbar" aria-label={label} aria-valuenow={m.used} aria-valuemax={m.limit ?? undefined}>
        <i style={{ width: m.limit === null ? "100%" : `${pct}%` }} className={m.limit === null ? "unlimited" : ""} />
      </div>
      <small>{help}</small>
    </div>
  );
}

function PlanCard({ p, current, canChange, onPick, busy }: { p: PlanInfo; current: boolean; canChange: boolean; onPick: () => void; busy: boolean }) {
  return (
    <article className={`panel planOption ${current ? "current" : ""}`}>
      <h3>{p.label}</h3>
      <p className="price">
        {p.price_paise === 0 ? "Free" : formatINRFromPaise(p.price_paise)}
        {p.price_paise > 0 && <small> / month + GST {formatINRFromPaise(p.gst_paise)}</small>}
      </p>
      <ul>
        <li>
          <Check /> {n(p.runs)} runs a month
        </li>
        <li>
          <Check /> {p.active_workflows === null ? "Unlimited" : p.active_workflows} active workflows
        </li>
        <li>
          <Check /> {p.seats} team members
        </li>
        <li>
          <Check /> {n(p.ai_calls)} AI calls a month
        </li>
        <li>
          <Check /> Run history kept {p.retention_days} days
        </li>
      </ul>
      {current ? (
        <Badge tone="success">Current plan</Badge>
      ) : (
        canChange && (
          <Button variant="secondary" onClick={onPick} disabled={busy}>
            Switch to {p.label}
          </Button>
        )
      )}
    </article>
  );
}

export function Billing() {
  const usage = useUsage();
  const { base, isAdmin } = useWs();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState<PlanInfo | null>(null);
  const change = useMutation({
    mutationFn: (plan: string) => api<Usage>(`${base}/plan`, { method: "PUT", body: { plan } }),
    onSuccess: (data) => {
      qc.setQueryData(["usage", base], data);
      qc.invalidateQueries({ queryKey: ["workspaces"] });
      qc.invalidateQueries({ queryKey: ["me"] });
      setConfirm(null);
    },
  });

  if (usage.isLoading) return <p className="emptyNote">Loading usage…</p>;
  if (!usage.data) return <FormError error={usage.error} />;
  const u = usage.data;
  const max = Math.max(1, ...u.daily_runs.map((d) => d.runs));
  const anyFull = Object.values(u.meters).some((m) => m.state === "full");

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Usage & plan</h1>
          <p>
            {u.plan.label} plan · {u.period.label} · resets {formatDate(u.period.end)}
          </p>
        </div>
      </div>

      {anyFull && (
        <div className="attentionBanner">
          <AlertTriangle />
          <div>
            <b>A limit has been reached</b>
            <p>New live runs or changes that need more are refused until next month or a plan change. Nothing already running was stopped, and test runs still work.</p>
          </div>
        </div>
      )}

      <div className="usageLayout">
        <article className="panel">
          <div className="panelHead">
            <div>
              <h3>This month</h3>
              <p>Admins get an email when a meter passes 80% and when it runs out.</p>
            </div>
            <Gauge />
          </div>
          {METERS.map(([k, label, help]) => (
            <MeterRow key={k} label={label} help={help} m={u.meters[k]} />
          ))}
        </article>
        <article className="panel">
          <div className="panelHead">
            <div>
              <h3>Live runs per day</h3>
              <p>{u.period.label}, in IST</p>
            </div>
          </div>
          <div className="dayBars" role="img" aria-label="Live runs per day this month">
            {u.daily_runs.map((d) => (
              <span key={d.date} title={`${formatDate(d.date)}: ${d.runs} run${d.runs === 1 ? "" : "s"}`}>
                <i style={{ height: `${(d.runs / max) * 100}%` }} />
              </span>
            ))}
          </div>
          <div className="dayAxis">
            <span>{formatDate(u.daily_runs[0]?.date ?? u.period.start)}</span>
            <span>{formatDate(u.daily_runs[u.daily_runs.length - 1]?.date ?? u.period.end)}</span>
          </div>
        </article>
      </div>

      <h2 className="sectionLabel">Plans</h2>
      <p className="pageNote">
        <Info /> Payments aren't connected yet, so {isAdmin ? "you can switch plan here directly" : "an admin can switch plan here"}. Every change is recorded in the audit log.
      </p>
      <div className="planGrid">
        {u.plans.map((p) => (
          <PlanCard key={p.key} p={p} current={p.key === u.plan.key} canChange={isAdmin} busy={change.isPending} onPick={() => setConfirm(p)} />
        ))}
      </div>

      {confirm && (
        <div className="modalWrap" role="dialog" aria-modal="true" aria-label="Change plan">
          <div className="modal">
            <h2>Switch to {confirm.label}?</h2>
            <p>
              Limits change straight away: {n(confirm.runs)} runs a month, {confirm.active_workflows ?? "unlimited"} active workflows, {confirm.seats} seats,{" "}
              {n(confirm.ai_calls)} AI calls, and run history kept {confirm.retention_days} days. Nothing already running is stopped.
            </p>
            {confirm.retention_days < u.plan.retention_days && (
              <p className="formError">Runs older than {confirm.retention_days} days will be deleted within a few hours.</p>
            )}
            <FormError error={change.error} />
            <div className="modalActions">
              <Button variant="ghost" onClick={() => setConfirm(null)}>
                Cancel
              </Button>
              <Button onClick={() => change.mutate(confirm.key)} disabled={change.isPending}>
                {change.isPending ? "Switching…" : `Switch to ${confirm.label}`}
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
