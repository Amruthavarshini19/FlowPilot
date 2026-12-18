import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { FieldError, FormError } from "@/components/forms";
import { ApiError, api, type Me, type Workspace } from "@/lib/api";
import { useMe, useSetMe, useWorkspace } from "@/lib/session";

const TIMEZONES = [
  ["Asia/Kolkata", "India Standard Time (IST) · UTC+5:30"],
  ["Asia/Dubai", "Gulf Standard Time · UTC+4"],
  ["Asia/Singapore", "Singapore Time · UTC+8"],
  ["Europe/London", "UK Time · UTC+0/+1"],
  ["America/New_York", "US Eastern Time · UTC−5/−4"],
  ["UTC", "Coordinated Universal Time (UTC)"],
] as const;

const TABS = ["Profile", "Workspace", "API keys & secrets", "Notifications", "Security"] as const;
type Tab = (typeof TABS)[number];
const READY: Tab[] = ["Profile", "Workspace"];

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
  const [tab, setTab] = useState<Tab>("Profile");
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
