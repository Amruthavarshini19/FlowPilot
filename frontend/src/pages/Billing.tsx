import { useState } from "react";
import {
  AlertTriangle,
  BadgeCheck,
  Check,
  CreditCard,
  FlaskConical,
  Gauge,
  Info,
  Receipt,
  RefreshCw,
} from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button } from "@/components/ui";
import { FormError } from "@/components/forms";
import {
  api,
  type CheckoutOrder,
  type Meter,
  type Payment,
  type PlanInfo,
  type Usage,
} from "@/lib/api";
import { formatDate, formatDateTime, formatINRFromPaise } from "@/lib/format";
import { openCheckout } from "@/lib/razorpay";
import { useUsage, useWs } from "@/lib/queries";

const METERS: Array<[keyof Usage["meters"], string, string]> = [
  [
    "runs",
    "Runs this month",
    "Live runs started by webhooks, schedules, Run now and replays. Test runs are free.",
  ],
  [
    "active_workflows",
    "Active workflows",
    "Published and switched on. Paused and draft workflows don't count.",
  ],
  ["seats", "Team seats", "Members plus pending invitations."],
  [
    "ai_calls",
    "FlowPilot AI calls",
    "Each AI step, generated workflow or failure explanation is one call.",
  ],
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
      <div
        className="meterBar"
        role="progressbar"
        aria-label={label}
        aria-valuenow={m.used}
        aria-valuemax={m.limit ?? undefined}
      >
        <i
          style={{ width: m.limit === null ? "100%" : `${pct}%` }}
          className={m.limit === null ? "unlimited" : ""}
        />
      </div>
      <small>{help}</small>
    </div>
  );
}

type Mode = {
  payments: boolean;
  current: boolean;
  isAdmin: boolean;
  paidUntil: string | null;
  currentPrice: number;
};

function actionLabel(p: PlanInfo, m: Mode): string | null {
  if (!m.isAdmin) return null;
  if (m.current)
    return m.payments && p.price_paise > 0 && m.paidUntil ? "Pay for next month" : null;
  if (p.price_paise === 0) return "Switch to Starter";
  if (!m.payments) return `Switch to ${p.label}`;
  return p.price_paise > m.currentPrice ? `Upgrade to ${p.label}` : `Switch to ${p.label}`;
}

function PlanCard({
  p,
  m,
  onPick,
  busy,
}: {
  p: PlanInfo;
  m: Mode;
  onPick: () => void;
  busy: boolean;
}) {
  const action = actionLabel(p, m);
  return (
    <article className={`panel planOption ${m.current ? "current" : ""}`}>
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
          <Check /> {p.active_workflows === null ? "Unlimited" : p.active_workflows} active
          workflows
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
      {m.current && (
        <div className="planStatus">
          <Badge tone="success">Current plan</Badge>
          {m.paidUntil && <small>Paid until {formatDate(m.paidUntil)}</small>}
        </div>
      )}
      {action && (
        <Button
          variant={m.payments && p.price_paise > 0 ? "primary" : "secondary"}
          onClick={onPick}
          disabled={busy}
        >
          {m.payments && p.price_paise > 0 && <CreditCard />}
          {action}
        </Button>
      )}
    </article>
  );
}

const METHOD: Record<string, string> = {
  card: "Card",
  upi: "UPI",
  netbanking: "Net banking",
  wallet: "Wallet",
  emi: "EMI",
};

function Payments({ base }: { base: string }) {
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["payments", base],
    queryFn: () => api<{ payments: Payment[] }>(`${base}/billing/payments`),
  });
  const check = useMutation({
    mutationFn: (orderId: string) =>
      api<{ payment: Payment }>(`${base}/billing/orders/${orderId}/check`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["payments", base] });
      qc.invalidateQueries({ queryKey: ["usage", base] });
    },
  });
  const rows = list.data?.payments ?? [];
  return (
    <article className="panel recent">
      <div className="panelHead">
        <div>
          <h3>Payments</h3>
          <p>
            Every order made through Razorpay, with its receipt number. Receipts are also emailed to
            admins.
          </p>
        </div>
        <Receipt />
      </div>
      {list.isLoading ? (
        <p className="emptyNote">Loading payments…</p>
      ) : rows.length === 0 ? (
        <p className="emptyNote">No payments yet.</p>
      ) : (
        <div className="tableScroll">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Receipt</th>
                <th>Plan</th>
                <th>Amount</th>
                <th>Paid with</th>
                <th>Covers</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td>{formatDateTime(p.paid_at ?? p.created_at)}</td>
                  <td>
                    <b>{p.receipt}</b>
                    {p.test_mode && <small>Test mode</small>}
                  </td>
                  <td>{p.plan === "business" ? "Business" : "Pro"}</td>
                  <td>
                    <b>{formatINRFromPaise(p.total_paise)}</b>
                    <small>incl. GST {formatINRFromPaise(p.gst_paise)}</small>
                  </td>
                  <td>{p.method ? (METHOD[p.method] ?? p.method) : "—"}</td>
                  <td>
                    {p.period_start && p.period_end
                      ? `${formatDate(p.period_start)} – ${formatDate(p.period_end)}`
                      : "—"}
                  </td>
                  <td>
                    {p.status === "paid" && <Badge tone="success">Paid</Badge>}
                    {p.status === "failed" && (
                      <span title={p.failure_reason ?? ""}>
                        <Badge tone="error">Failed</Badge>
                        {p.failure_reason && <small>{p.failure_reason}</small>}
                      </span>
                    )}
                    {p.status === "created" && p.order_id && (
                      <Button
                        variant="ghost"
                        onClick={() => check.mutate(p.order_id!)}
                        disabled={check.isPending}
                      >
                        <RefreshCw /> Check payment
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <FormError error={check.error} />
    </article>
  );
}

type PayStage = "confirm" | "opening" | "checkout" | "verifying" | "done";

function PayDialog({
  p,
  u,
  base,
  onClose,
}: {
  p: PlanInfo;
  u: Usage;
  base: string;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [stage, setStage] = useState<PayStage>("confirm");
  const [error, setError] = useState<unknown>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [paid, setPaid] = useState<Payment | null>(null);
  const extending = u.plan.key === p.key && !!u.paid_until;
  const leftover = !extending && u.paid_until && u.plan.price_paise > 0;

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["usage", base] });
    qc.invalidateQueries({ queryKey: ["payments", base] });
    qc.invalidateQueries({ queryKey: ["workspaces"] });
    qc.invalidateQueries({ queryKey: ["me"] });
  };

  async function pay() {
    setError(null);
    setFailed(null);
    setStage("opening");
    try {
      const order = await api<CheckoutOrder>(`${base}/billing/orders`, {
        method: "POST",
        body: { plan: p.key },
      });
      setStage("checkout");
      const result = await openCheckout(order, (reason) => setFailed(reason));
      if (!result) {
        refresh();
        setStage("confirm");
        return;
      }
      setStage("verifying");
      const out = await api<{ payment: Payment }>(`${base}/billing/verify`, {
        method: "POST",
        body: result,
      });
      setPaid(out.payment);
      setStage("done");
      refresh();
    } catch (e) {
      setError(e);
      setStage("confirm");
      refresh();
    }
  }

  if (stage === "done" && paid) {
    return (
      <div className="modalWrap" role="dialog" aria-modal="true" aria-label="Payment received">
        <div className="modal">
          <h2>
            <BadgeCheck className="okIcon" /> Payment received
          </h2>
          <p>
            {formatINRFromPaise(paid.total_paise)} paid
            {paid.method ? ` with ${METHOD[paid.method] ?? paid.method}` : ""}. You're on the{" "}
            <b>{p.label}</b> plan until <b>{formatDate(paid.period_end!)}</b>. The new limits apply
            now.
          </p>
          <p className="pageNote">
            Receipt <b>{paid.receipt}</b> has been emailed to the workspace admins.
            {paid.test_mode && " This was a test-mode payment: no real money moved."}
          </p>
          <div className="modalActions">
            <Button onClick={onClose}>Done</Button>
          </div>
        </div>
      </div>
    );
  }

  const busy = stage !== "confirm";
  return (
    <div className="modalWrap" role="dialog" aria-modal="true" aria-label={`Pay for ${p.label}`}>
      <div className="modal">
        <h2>{extending ? `Pay for another month of ${p.label}` : `Upgrade to ${p.label}`}</h2>
        <dl className="payBreakdown">
          <dt>{p.label} plan, 30 days</dt>
          <dd>{formatINRFromPaise(p.price_paise)}</dd>
          <dt>GST 18%</dt>
          <dd>{formatINRFromPaise(p.gst_paise)}</dd>
          <dt>Total</dt>
          <dd>
            <b>{formatINRFromPaise(p.total_paise)}</b>
          </dd>
        </dl>
        <p>
          {extending
            ? `The new month starts when the current one ends on ${formatDate(u.paid_until!)}.`
            : `Starts as soon as the payment is confirmed: ${n(p.runs)} runs a month, ${p.active_workflows ?? "unlimited"} active workflows, ${p.seats} seats and ${n(p.ai_calls)} AI calls.`}
        </p>
        {leftover && (
          <p className="formError">
            The days left on your current {u.plan.label} period aren't carried over.
          </p>
        )}
        {u.payments.test_mode && (
          <p className="pageNote testNote">
            <FlaskConical /> Razorpay <b>test mode</b>: no real money moves. Pay with UPI ID{" "}
            <code>success@razorpay</code>, or a test card from{" "}
            <a
              href="https://razorpay.com/docs/payments/payments/test-card-details/"
              target="_blank"
              rel="noreferrer"
            >
              Razorpay's list
            </a>
            .
          </p>
        )}
        {failed && stage === "checkout" && (
          <p className="formError">
            That attempt failed: {failed} You can try again in the checkout window.
          </p>
        )}
        <FormError error={error} />
        <div className="modalActions">
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={pay} disabled={busy}>
            <CreditCard />
            {stage === "opening"
              ? "Opening Razorpay…"
              : stage === "checkout"
                ? "Waiting for payment…"
                : stage === "verifying"
                  ? "Confirming payment…"
                  : `Pay ${formatINRFromPaise(p.total_paise)}`}
          </Button>
        </div>
      </div>
    </div>
  );
}

export function Billing() {
  const usage = useUsage();
  const { base, isAdmin } = useWs();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState<PlanInfo | null>(null);
  const [paying, setPaying] = useState<PlanInfo | null>(null);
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
            <p>
              New live runs or changes that need more are refused until next month or a plan change.
              Nothing already running was stopped, and test runs still work.
            </p>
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
              <span
                key={d.date}
                title={`${formatDate(d.date)}: ${d.runs} run${d.runs === 1 ? "" : "s"}`}
              >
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
      {u.payments.enabled ? (
        <p className="pageNote">
          {u.payments.test_mode ? <FlaskConical /> : <Info />}{" "}
          {u.payments.test_mode ? (
            <>
              Payments run through Razorpay in <b>test mode</b>: checkout is real, but no real money
              moves.{" "}
            </>
          ) : (
            "Payments run through Razorpay. "
          )}
          Each payment covers 30 days, then the workspace returns to Starter unless you pay again.
          {!isAdmin && " Only admins can change the plan."}
        </p>
      ) : (
        <p className="pageNote">
          <Info /> Payments aren't connected yet, so{" "}
          {isAdmin ? "you can switch plan here directly" : "an admin can switch plan here"}. Every
          change is recorded in the audit log.
        </p>
      )}
      <div className="planGrid">
        {u.plans.map((p) => (
          <PlanCard
            key={p.key}
            p={p}
            m={{
              payments: u.payments.enabled,
              current: p.key === u.plan.key,
              isAdmin,
              paidUntil: u.paid_until,
              currentPrice: u.plan.price_paise,
            }}
            busy={change.isPending}
            onPick={() => (u.payments.enabled && p.price_paise > 0 ? setPaying(p) : setConfirm(p))}
          />
        ))}
      </div>
      {isAdmin && u.payments.enabled && <Payments base={base} />}
      {paying && <PayDialog p={paying} u={u} base={base} onClose={() => setPaying(null)} />}

      {confirm && (
        <div className="modalWrap" role="dialog" aria-modal="true" aria-label="Change plan">
          <div className="modal">
            <h2>Switch to {confirm.label}?</h2>
            <p>
              Limits change straight away: {n(confirm.runs)} runs a month,{" "}
              {confirm.active_workflows ?? "unlimited"} active workflows, {confirm.seats} seats,{" "}
              {n(confirm.ai_calls)} AI calls, and run history kept {confirm.retention_days} days.
              Nothing already running is stopped.
            </p>
            {u.paid_until && confirm.price_paise === 0 && (
              <p className="formError">
                The rest of the paid {u.plan.label} period (until {formatDate(u.paid_until)}) is
                given up. Payments aren't refunded.
              </p>
            )}
            {confirm.retention_days < u.plan.retention_days && (
              <p className="formError">
                Runs older than {confirm.retention_days} days will be deleted within a few hours.
              </p>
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
