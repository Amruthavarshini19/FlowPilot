import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button } from "@/components/ui";
import { ago } from "@/components/run";
import { formatDateTime } from "@/lib/format";
import { FieldError, FormError, PasswordInput } from "@/components/forms";
import { ApiError, api, type AlertSettings, type Me, type Workspace } from "@/lib/api";
import { useAlertSettings, useConnections, useWs } from "@/lib/queries";
import { useNavigate } from "react-router-dom";
import { useMe, useSetMe, useWorkspace } from "@/lib/session";

const TIMEZONES = [
  ["Asia/Kolkata", "India Standard Time (IST) · UTC+5:30"],
  ["Asia/Dubai", "Gulf Standard Time · UTC+4"],
  ["Asia/Singapore", "Singapore Time · UTC+8"],
  ["Europe/London", "UK Time · UTC+0/+1"],
  ["America/New_York", "US Eastern Time · UTC−5/−4"],
  ["UTC", "Coordinated Universal Time (UTC)"],
] as const;

const TABS = ["Profile", "Workspace", "Failure alerts", "API keys & secrets", "Security"] as const;
type Tab = (typeof TABS)[number];
const READY: Tab[] = ["Profile", "Workspace", "Failure alerts", "API keys & secrets", "Security"];

function Saved({ show }: { show: boolean }) {
  return show ? (
    <span className="savedNote" role="status">
      <Check /> Saved
    </span>
  ) : null;
}

function ProfileForm() {
  const { data: me } = useMe();
  const setMe = useSetMe();
  const [name, setName] = useState(me?.user.name ?? "");
  const [timezone, setTimezone] = useState(me?.user.timezone ?? "Asia/Kolkata");
  const save = useMutation({
    mutationFn: () => api<Me>("/me", { method: "PATCH", body: { name, timezone } }),
    onSuccess: setMe,
  });
  const fields = save.error instanceof ApiError ? save.error.fieldErrors : {};
  return (
    <form
      className="panel settingsForm"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <h2>Profile</h2>
      <p>Your personal details and local preferences.</p>
      <label htmlFor="p-name">Full name</label>
      <input id="p-name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />
      <FieldError message={fields.name} />
      <label htmlFor="p-email">Email</label>
      <input id="p-email" value={me?.user.email ?? ""} disabled />
      <label htmlFor="p-tz">Timezone</label>
      <select id="p-tz" value={timezone} onChange={(e) => setTimezone(e.target.value)}>
        {TIMEZONES.map(([id, label]) => (
          <option key={id} value={id}>
            {label}
          </option>
        ))}
      </select>
      <FormError error={Object.keys(fields).length ? null : save.error} />
      <div className="formRow">
        <Button type="submit" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save changes"}
        </Button>
        <Saved show={save.isSuccess} />
      </div>
    </form>
  );
}

function WorkspaceForm() {
  const qc = useQueryClient();
  const { workspace: current } = useWorkspace();
  const ws = useQuery({
    queryKey: ["workspace", current?.id],
    queryFn: () => api<Workspace>(`/workspaces/${current!.id}`),
    enabled: !!current,
  });
  const [form, setForm] = useState({ name: "", timezone: "Asia/Kolkata", gstin: "", billing_address: "" });
  useEffect(() => {
    if (ws.data)
      setForm({
        name: ws.data.name,
        timezone: ws.data.timezone,
        gstin: ws.data.gstin ?? "",
        billing_address: ws.data.billing_address ?? "",
      });
  }, [ws.data]);

  const save = useMutation({
    mutationFn: () => api<Workspace>(`/workspaces/${current!.id}`, { method: "PATCH", body: form }),
    onSuccess: (data) => {
      qc.setQueryData(["workspace", data.id], data);
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
  const fields = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const canEdit = ws.data?.role === "admin";
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [k]: e.target.value });

  if (!ws.data) return <article className="panel settingsForm">{ws.isError ? "Couldn't load the workspace." : "Loading…"}</article>;

  return (
    <form
      className="panel settingsForm"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <h2>Workspace</h2>
      <p>{canEdit ? "Shared by everyone in this workspace." : "Only workspace admins can change these settings."}</p>
      <fieldset disabled={!canEdit} className="plainFieldset">
        <label htmlFor="w-name">Workspace name</label>
        <input id="w-name" value={form.name} onChange={set("name")} required maxLength={120} />
        <FieldError message={fields.name} />
        <label htmlFor="w-tz">Timezone for schedules and messages</label>
        <select id="w-tz" value={form.timezone} onChange={set("timezone")}>
          {TIMEZONES.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        <label htmlFor="w-gstin">GSTIN (optional)</label>
        <input id="w-gstin" value={form.gstin} onChange={set("gstin")} placeholder="33ABCDE1234F1Z5" maxLength={15} className="mono" />
        <FieldError message={fields.gstin} />
        <label htmlFor="w-addr">Billing address (optional)</label>
        <textarea id="w-addr" value={form.billing_address} onChange={set("billing_address")} maxLength={500} rows={3} />
      </fieldset>
      <FormError error={Object.keys(fields).length ? null : save.error} />
      {canEdit && (
        <div className="formRow">
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save changes"}
          </Button>
          <Saved show={save.isSuccess} />
        </div>
      )}
    </form>
  );
}

export function Settings() {
  const [tab, setTab] = useState<Tab>(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    return (TABS as readonly string[]).includes(t ?? "") ? (t as Tab) : "Profile";
  });
  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Settings</h1>
          <p>Manage your profile, workspace, notifications and security.</p>
        </div>
      </div>
      <div className="settingsLayout">
        <div className="settingsTabs" role="tablist">
          {TABS.map((t) => (
            <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>
              {t}
              {!READY.includes(t) && <small className="soon">Soon</small>}
            </button>
          ))}
        </div>
        {tab === "Profile" && <ProfileForm />}
        {tab === "Workspace" && <WorkspaceForm />}
        {tab === "Failure alerts" && <AlertsForm />}
        {tab === "API keys & secrets" && <SecretsPointer />}
        {tab === "Security" && <SecurityPanel />}
        {!READY.includes(tab) && (
          <article className="panel settingsForm">
            <h2>{tab}</h2>
            <p>This section is being built. It arrives with teams, connections and alerts.</p>
          </article>
        )}
      </div>
    </>
  );
}

function AlertsForm() {
  const { base, isAdmin } = useWs();
  const qc = useQueryClient();
  const current = useAlertSettings();
  const slack = (useConnections().data?.items ?? []).filter((c) => c.provider === "slack");
  const [form, setForm] = useState<AlertSettings | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (current.data && !form) setForm(current.data);
  }, [current.data, form]);
  const save = useMutation({
    mutationFn: () => api<AlertSettings>(`${base}/alerts`, { method: "PUT", body: form }),
    onSuccess: (data) => {
      qc.setQueryData(["alerts", base], data);
      setSaved(true);
    },
  });
  if (!form) return <article className="panel settingsForm">Loading…</article>;
  return (
    <form className="panel settingsForm" onSubmit={(e) => { e.preventDefault(); setSaved(false); save.mutate(); }}>
      <h2>Failure alerts</h2>
      <p>When a run fails, has an unknown outcome or needs attention, FlowPilot tells you here. At most one alert per workflow every 10 minutes, so a burst of failures doesn't flood you.</p>
      <label className="checkbox">
        <input type="checkbox" checked={form.email_admins} disabled={!isAdmin} onChange={(e) => setForm({ ...form, email_admins: e.target.checked })} />
        Email every admin of this workspace
      </label>
      <label htmlFor="alert-slack">Also post to Slack</label>
      <select id="alert-slack" value={form.slack_connection_id ?? ""} disabled={!isAdmin} onChange={(e) => setForm({ ...form, slack_connection_id: e.target.value || null })}>
        <option value="">Don't post to Slack</option>
        {slack.map((c) => <option key={c.id} value={c.id}>{c.account}{c.status === "broken" ? " (needs reconnecting)" : ""}</option>)}
      </select>
      {slack.length === 0 && <small>Connect a Slack channel on the Connections page to use it here.</small>}
      <h2 className="subHead">Weekly summary</h2>
      <label className="checkbox">
        <input type="checkbox" checked={form.weekly_summary ?? true} disabled={!isAdmin} onChange={(e) => setForm({ ...form, weekly_summary: e.target.checked })} />
        Email admins a summary every Monday morning: runs, what needs attention, busiest workflows and time saved
      </label>
      {isAdmin && <WeeklyNow />}
      <FormError error={save.error} />
      {isAdmin ? (
        <div className="formActions">
          <Button type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save"}</Button>
          <Saved show={saved} />
        </div>
      ) : (
        <small>Only admins can change where alerts go.</small>
      )}
    </form>
  ); // prettier-ignore
}

function SecretsPointer() {
  const navigate = useNavigate();
  return (
    <article className="panel settingsForm">
      <h2>API keys & secrets</h2>
      <p>Secrets live on the Connections page next to your other accounts. They're encrypted, never shown again after saving, and hidden in run logs. Use them in an HTTP request step as <code>{"{{ secrets.NAME }}"}</code>.</p>
      <Button onClick={() => navigate("/connections")}>Open Connections</Button>
    </article>
  );
}

/** Addresses inside Docker or a home network say nothing useful about where someone signed in. */
function isPrivateIp(ip: string): boolean {
  return /^(10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|::1|fc|fd)/.test(ip);
}

type SecurityInfo = {
  has_password: boolean;
  google_linked: boolean;
  email: string;
  sessions: Array<{ id: string; device: string; ip: string | null; signed_in_at: string; last_active_at: string; current: boolean; remembered: boolean }>;
};

/** Password (change, or set one for Google sign-ins) and every signed-in device, with sign-out. */
function SecurityPanel() {
  const qc = useQueryClient();
  const sec = useQuery({ queryKey: ["security"], queryFn: () => api<SecurityInfo>("/me/security") });
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [done, setDone] = useState(false);
  const pw = useMutation({
    mutationFn: () => api<void>("/me/password", { method: "POST", body: { current_password: current || null, new_password: next } }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      setDone(true);
      qc.invalidateQueries({ queryKey: ["security"] });
    },
  });
  const signOut = useMutation({
    mutationFn: (id: string | "others") =>
      api<void>(id === "others" ? "/me/sessions/sign-out-others" : `/me/sessions/${id}`, { method: id === "others" ? "POST" : "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["security"] }),
  });
  const s = sec.data;
  if (!s) return <article className="panel settingsForm">{sec.isError ? <FormError error={sec.error} /> : <p className="emptyNote">Loading…</p>}</article>;
  const others = s.sessions.filter((x) => !x.current);
  return (
    <div className="securityStack">
      <form
        className="panel settingsForm"
        onSubmit={(e) => {
          e.preventDefault();
          setDone(false);
          pw.mutate();
        }}
      >
        <h2>{s.has_password ? "Change password" : "Set a password"}</h2>
        <p>
          {s.has_password
            ? "Other devices are signed out when you change it, and we email you to confirm."
            : `You sign in with Google. Set a password to also log in with ${s.email} and a password.`}
        </p>
        {s.has_password && (
          <>
            <label htmlFor="cur-pw">Current password</label>
            <PasswordInput id="cur-pw" value={current} onChange={setCurrent} autoComplete="current-password" />
          </>
        )}
        <label htmlFor="new-pw">New password</label>
        <PasswordInput id="new-pw" value={next} onChange={setNext} autoComplete="new-password" />
        <small className="fieldHelp">At least 8 characters. A few unrelated words work well.</small>
        <FormError error={pw.error} />
        {done && (
          <p className="savedNote">
            <Check /> Password {s.has_password ? "changed" : "set"}. Other devices were signed out.
          </p>
        )}
        <div>
          <Button type="submit" disabled={pw.isPending || next.length < 8 || (s.has_password && !current)}>
            {pw.isPending ? "Saving…" : s.has_password ? "Change password" : "Set password"}
          </Button>
        </div>
      </form>

      <article className="panel settingsForm">
        <h2>Signed-in devices</h2>
        <p>
          Every browser where you're logged in. Sign out any you don't recognise, then change your password.
          {s.google_linked ? " Google sign-in is linked to this account." : ""}
        </p>
        <ul className="deviceList">
          {s.sessions.map((d) => (
            <li key={d.id}>
              <div>
                <b>
                  {d.device} {d.current && <Badge tone="success">This device</Badge>}
                </b>
                <small>
                  {d.ip && !isPrivateIp(d.ip) ? `${d.ip} · ` : ""}last active {ago(d.last_active_at)} · signed in {formatDateTime(d.signed_in_at)}
                  {d.remembered ? " · remembered for 30 days" : ""}
                </small>
              </div>
              {!d.current && (
                <Button variant="ghost" onClick={() => signOut.mutate(d.id)} disabled={signOut.isPending}>
                  Sign out
                </Button>
              )}
            </li>
          ))}
        </ul>
        <FormError error={signOut.error} />
        {others.length > 0 && (
          <div>
            <Button variant="secondary" onClick={() => signOut.mutate("others")} disabled={signOut.isPending}>
              Sign out all other devices
            </Button>
          </div>
        )}
      </article>
    </div>
  );
}

function WeeklyNow() {
  const { base } = useWs();
  const send = useMutation({ mutationFn: () => api<{ sent_to: string }>(`${base}/weekly-summary/send`, { method: "POST" }) });
  return (
    <div className="weeklyNow">
      <Button type="button" variant="ghost" onClick={() => send.mutate()} disabled={send.isPending}>
        {send.isPending ? "Sending…" : "Send me this week's summary now"}
      </Button>
      {send.data && <small>Sent to {send.data.sent_to}. It arrives in a minute.</small>}
      <FormError error={send.error} />
    </div>
  );
}
